"""
eBay 商品信息爬虫
支持爬取 eBay 搜索列表页和商品详情页的信息：标题、价格、成色、运费、卖家等。
"""

import re
import time
import csv
import json
import logging
from dataclasses import dataclass, field, asdict
from typing import Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


@dataclass
class EbayItem:
    """eBay 商品数据结构"""
    title: str = ""
    price: str = ""
    original_price: str = ""       # 划线原价
    condition: str = ""
    shipping: str = ""
    location: str = ""
    sold_count: str = ""           # 已售数量
    seller_name: str = ""
    seller_feedback: str = ""      # 好评率
    item_url: str = ""
    image_url: str = ""
    listing_type: str = ""         # 拍卖/一口价
    bid_count: str = ""            # 出价次数（拍卖）


class EbayScraper:
    """eBay 爬虫"""

    BASE_URL = "https://www.ebay.com"

    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/125.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8,zh;q=0.7",
        "Accept-Encoding": "gzip, deflate, br",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }

    def __init__(self, timeout: int = 15, delay: float = 1.0):
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)
        self.timeout = timeout
        self.delay = delay  # 请求间隔，避免被封

    def _get(self, url: str) -> Optional[BeautifulSoup]:
        """发送 GET 请求并返回 BeautifulSoup 对象"""
        logger.info(f"Fetching: {url}")
        try:
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except requests.RequestException as e:
            logger.error(f"Request failed: {e}")
            return None

    # ------------------------------------------------------------------
    # 搜索列表页
    # ------------------------------------------------------------------

    def search(self, keyword: str, max_pages: int = 1) -> list[EbayItem]:
        """
        搜索 eBay 商品
        :param keyword: 搜索关键词
        :param max_pages: 最大爬取页数
        """
        items: list[EbayItem] = []
        for page in range(1, max_pages + 1):
            url = f"{self.BASE_URL}/sch/i.html?_nkw={requests.utils.quote(keyword)}&_pgn={page}"
            soup = self._get(url)
            if not soup:
                continue
            page_items = self._parse_search_results(soup)
            items.extend(page_items)
            logger.info(f"Page {page}: found {len(page_items)} items")
            if page < max_pages:
                time.sleep(self.delay)
        return items

    def _parse_search_results(self, soup: BeautifulSoup) -> list[EbayItem]:
        """解析搜索结果页"""
        items = []
        # eBay 搜索结果列表项
        for li in soup.select("li.s-item"):
            item = EbayItem()

            # 标题
            title_el = li.select_one(".s-item__title")
            if title_el:
                item.title = title_el.get_text(strip=True)

            # 价格
            price_el = li.select_one(".s-item__price")
            if price_el:
                item.price = price_el.get_text(strip=True)

            # 原价（划线价）
            original_el = li.select_one(".s-item__original-price, .s-item__additional-price")
            if original_el:
                item.original_price = original_el.get_text(strip=True)

            # 成色
            condition_el = li.select_one(".s-item__subtitle, .SECONDARY_INFO")
            if condition_el:
                item.condition = condition_el.get_text(strip=True)

            # 运费
            shipping_el = li.select_one(".s-item__shipping, .s-item__logisticsCost")
            if shipping_el:
                item.shipping = shipping_el.get_text(strip=True)

            # 所在地
            location_el = li.select_one(".s-item__location")
            if location_el:
                item.location = location_el.get_text(strip=True)

            # 已售数量
            sold_el = li.select_one(".s-item__quantitySold, .s-item__hotness")
            if sold_el:
                item.sold_count = sold_el.get_text(strip=True)

            # 商品链接
            link_el = li.select_one("a.s-item__link")
            if link_el and link_el.get("href"):
                item.item_url = urljoin(self.BASE_URL, link_el["href"])

            # 图片
            img_el = li.select_one(".s-item__image img")
            if img_el and img_el.get("src"):
                item.image_url = img_el["src"]

            # 卖家信息（搜索页有时有）
            seller_el = li.select_one(".s-item__seller-info-text")
            if seller_el:
                item.seller_name = seller_el.get_text(strip=True)

            # 拍卖 / 一口价
            type_el = li.select_one(".s-item__purchase-options, .s-item__bidCount")
            if type_el:
                text = type_el.get_text(strip=True)
                item.listing_type = text
                if "bid" in text.lower():
                    item.bid_count = text

            if item.title:
                items.append(item)

        return items

    # ------------------------------------------------------------------
    # 商品详情页
    # ------------------------------------------------------------------

    def get_item_detail(self, url: str) -> Optional[EbayItem]:
        """爬取单个商品详情页"""
        soup = self._get(url)
        if not soup:
            return None

        item = EbayItem(item_url=url)

        # 标题
        title_el = soup.select_one("h1.x-item-title__mainTitle span, h1.it-ttl")
        if title_el:
            item.title = title_el.get_text(strip=True)

        # 价格（优先取当前价格）
        price_el = soup.select_one(
            "div.x-price-primary span, "
            "span.ux-textspans--BOLD, "
            ".x-item-price span, "
            ".vi-price .bold"
        )
        if price_el:
            item.price = price_el.get_text(strip=True)

        # 原价
        original_el = soup.select_one(
            "span.ux-textspans--STRIKETHROUGH, "
            ".x-item-price__original, "
            ".vi-originalPrice"
        )
        if original_el:
            item.original_price = original_el.get_text(strip=True)

        # 成色
        condition_el = soup.select_one(
            "div.x-item-condition-text span, "
            ".x-item-condition-max-view .ux-textspans, "
            ".itemAttr .u-flL, "
            "#vi-itm-cond"
        )
        if condition_el:
            item.condition = condition_el.get_text(strip=True)

        # 运费
        shipping_el = soup.select_one(
            "div.ux-labels-values__values-content div span.ux-textspans, "
            ".shipping-details, "
            "#fshippingCost span"
        )
        if shipping_el:
            item.shipping = shipping_el.get_text(strip=True)
        else:
            # 备用：尝试多种运费选择器
            for sel in [".d-shipping-minview", "#shSummary", ".vi-acc-del-range"]:
                el = soup.select_one(sel)
                if el:
                    item.shipping = el.get_text(" ", strip=True)
                    break

        # 所在地
        location_el = soup.select_one(
            "div.ux-labels-values--itemLocation .ux-textspans, "
            ".item-location, "
            "#itemLocation"
        )
        if location_el:
            item.location = location_el.get_text(strip=True)

        # 已售 / 库存
        sold_el = soup.select_one(
            "div.d-quantity__availability .ux-textspans, "
            ".vi-qtyS, "
            "#qtySubTxt"
        )
        if sold_el:
            item.sold_count = sold_el.get_text(strip=True)

        # 卖家名
        seller_el = soup.select_one(
            "div.x-sellercard-atf__data__about-seller a.ux-action, "
            ".mbg-nw, "
            "#RightSummaryPanel a[href*='fdbk']"
        )
        if seller_el:
            item.seller_name = seller_el.get_text(strip=True)

        # 好评率
        feedback_el = soup.select_one(
            ".x-sellercard-atf__data__feedback, "
            ".mbg-l a"
        )
        if feedback_el:
            item.seller_feedback = feedback_el.get_text(strip=True)

        # 拍卖出价次数
        bid_el = soup.select_one("#qty-test, .vi-bidcount, #bidCount")
        if bid_el:
            item.bid_count = bid_el.get_text(strip=True)

        return item

    # ------------------------------------------------------------------
    # 导出
    # ------------------------------------------------------------------

    def save_to_csv(self, items: list[EbayItem], filename: str):
        """保存为 CSV 文件"""
        if not items:
            logger.warning("No items to save.")
            return
        with open(filename, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=asdict(items[0]).keys())
            writer.writeheader()
            for item in items:
                writer.writerow(asdict(item))
        logger.info(f"Saved {len(items)} items to {filename}")

    def save_to_json(self, items: list[EbayItem], filename: str):
        """保存为 JSON 文件"""
        data = [asdict(item) for item in items]
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info(f"Saved {len(items)} items to {filename}")


# ------------------------------------------------------------------
# 使用示例
# ------------------------------------------------------------------

if __name__ == "__main__":
    scraper = EbayScraper(delay=2.0)

    # ---- 方式1：搜索商品 ----
    print("=" * 50)
    print("搜索: iPhone 15")
    items = scraper.search("iPhone 15", max_pages=1)
    for item in items[:5]:
        print(f"  {item.title[:60]:<60s} | {item.price:<15s} | {item.condition}")

    scraper.save_to_csv(items, "ebay_search_results.csv")

    # ---- 方式2：爬取单个商品详情 ----
    print("\n" + "=" * 50)
    print("商品详情示例")
    # 替换为实际 URL
    detail_url = "https://cn.ebay.com/b/Dell/bn_21823255"
    detail = scraper.get_item_detail(detail_url)
    if detail:
        print(f"  标题: {detail.title}")
        print(f"  价格: {detail.price}")
        print(f"  成色: {detail.condition}")
        print(f"  运费: {detail.shipping}")
        print(f"  卖家: {detail.seller_name}")
