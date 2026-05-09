"""
eBay 商品爬虫 - Selenium 版
适用于 requests 无法正确渲染的 JavaScript 动态页面。
需要安装 Chrome 浏览器和对应版本的 ChromeDriver。
"""

import csv
import json
import logging
import time
from dataclasses import dataclass, asdict
from typing import Optional

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


@dataclass
class EbayItem:
    title: str = ""
    price: str = ""
    original_price: str = ""
    condition: str = ""
    shipping: str = ""
    location: str = ""
    sold_count: str = ""
    seller_name: str = ""
    seller_feedback: str = ""
    item_url: str = ""
    image_url: str = ""
    listing_type: str = ""
    bid_count: str = ""


class EbaySeleniumScraper:
    BASE_URL = "https://www.ebay.com"

    def __init__(self, headless: bool = True, delay: float = 2.0):
        self.delay = delay
        options = Options()
        if headless:
            options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)
        options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
        )

        self.driver = webdriver.Chrome(options=options)
        self.driver.execute_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        self.wait = WebDriverWait(self.driver, 15)

    def close(self):
        self.driver.quit()

    def _safe_find(self, by: By, selector: str, default: str = "") -> str:
        """安全查找元素文本"""
        try:
            el = self.driver.find_element(by, selector)
            return el.text.strip() or el.get_attribute("textContent").strip()
        except NoSuchElementException:
            return default

    def _safe_finds(self, by: By, selector: str) -> list:
        try:
            return self.driver.find_elements(by, selector)
        except NoSuchElementException:
            return []

    # ------------------------------------------------------------------
    # 搜索
    # ------------------------------------------------------------------

    def search(self, keyword: str, max_pages: int = 1) -> list[EbayItem]:
        items: list[EbayItem] = []
        for page in range(1, max_pages + 1):
            url = f"{self.BASE_URL}/sch/i.html?_nkw={keyword}&_pgn={page}"
            self.driver.get(url)
            time.sleep(self.delay)
            self._scroll_page()
            page_items = self._parse_search_results()
            items.extend(page_items)
            logger.info(f"Page {page}: {len(page_items)} items")
        return items

    def _scroll_page(self, scrolls: int = 3):
        """向下滚动以加载懒加载内容"""
        for _ in range(scrolls):
            self.driver.execute_script("window.scrollBy(0, 800)")
            time.sleep(0.5)

    def _parse_search_results(self) -> list[EbayItem]:
        items = []
        cards = self._safe_finds(By.CSS_SELECTOR, "li.s-item")
        for card in cards:
            item = EbayItem()

            try:
                item.title = card.find_element(By.CSS_SELECTOR, ".s-item__title").text.strip()
            except NoSuchElementException:
                continue

            item.price = self._safe_find_in(card, ".s-item__price")
            item.original_price = self._safe_find_in(card, ".s-item__original-price, .s-item__additional-price")
            item.condition = self._safe_find_in(card, ".s-item__subtitle, .SECONDARY_INFO")
            item.shipping = self._safe_find_in(card, ".s-item__shipping, .s-item__logisticsCost")
            item.location = self._safe_find_in(card, ".s-item__location")

            sold = self._safe_find_in(card, ".s-item__quantitySold, .s-item__hotness")
            if sold:
                item.sold_count = sold

            try:
                link = card.find_element(By.CSS_SELECTOR, "a.s-item__link")
                item.item_url = link.get_attribute("href") or ""
            except NoSuchElementException:
                pass

            try:
                img = card.find_element(By.CSS_SELECTOR, ".s-item__image img")
                item.image_url = img.get_attribute("src") or ""
            except NoSuchElementException:
                pass

            item.seller_name = self._safe_find_in(card, ".s-item__seller-info-text")
            item.listing_type = self._safe_find_in(card, ".s-item__purchase-options, .s-item__bidCount")

            items.append(item)
        return items

    def _safe_find_in(self, parent, selector: str, default: str = "") -> str:
        try:
            return parent.find_element(By.CSS_SELECTOR, selector).text.strip()
        except NoSuchElementException:
            return default

    # ------------------------------------------------------------------
    # 商品详情
    # ------------------------------------------------------------------

    def get_item_detail(self, url: str) -> Optional[EbayItem]:
        self.driver.get(url)
        time.sleep(self.delay)
        self._scroll_page(2)

        item = EbayItem(item_url=url)

        item.title = self._safe_find(
            By.CSS_SELECTOR,
            "h1.x-item-title__mainTitle span, h1.it-ttl, .it-ttl"
        )

        item.price = self._safe_find(
            By.CSS_SELECTOR,
            "div.x-price-primary span.ux-textspans, "
            "span.ux-textspans--BOLD, "
            ".x-item-price span"
        )

        item.original_price = self._safe_find(
            By.CSS_SELECTOR,
            "span.ux-textspans--STRIKETHROUGH, .x-item-price__original"
        )

        item.condition = self._safe_find(
            By.CSS_SELECTOR,
            "div.x-item-condition-text span.ux-textspans, "
            "#vi-itm-cond, .x-item-condition-max-view"
        )

        item.shipping = self._safe_find(
            By.CSS_SELECTOR,
            "div.ux-labels-values__values-content span.ux-textspans, "
            ".d-shipping-minview, #fshippingCost span"
        )

        item.location = self._safe_find(
            By.CSS_SELECTOR,
            "div.ux-labels-values--itemLocation .ux-textspans, "
            "#itemLocation"
        )

        item.sold_count = self._safe_find(
            By.CSS_SELECTOR,
            "div.d-quantity__availability .ux-textspans, "
            "#qtySubTxt"
        )

        item.seller_name = self._safe_find(
            By.CSS_SELECTOR,
            "div.x-sellercard-atf__data__about-seller a.ux-action, "
            ".mbg-nw"
        )

        item.seller_feedback = self._safe_find(
            By.CSS_SELECTOR,
            ".x-sellercard-atf__data__feedback"
        )

        item.bid_count = self._safe_find(
            By.CSS_SELECTOR,
            "#qty-test, .vi-bidcount"
        )

        # 图片
        try:
            img = self.driver.find_element(
                By.CSS_SELECTOR, ".ux-image-carousel-item img, #icImg"
            )
            item.image_url = img.get_attribute("src") or ""
        except NoSuchElementException:
            pass

        return item

    # ------------------------------------------------------------------
    # 导出
    # ------------------------------------------------------------------

    def save_to_csv(self, items: list[EbayItem], filename: str):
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
        data = [asdict(item) for item in items]
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info(f"Saved {len(items)} items to {filename}")


# ------------------------------------------------------------------
# 使用示例
# ------------------------------------------------------------------

if __name__ == "__main__":
    scraper = EbaySeleniumScraper(headless=False, delay=2.0)

    try:
        # ---- 搜索 ----
        print("搜索: iPhone 15\n")
        items = scraper.search("iPhone 15", max_pages=1)
        for item in items[:10]:
            print(f"  {item.title[:60]:<60s} | {item.price:<15s} | {item.location}")

        scraper.save_to_csv(items, "ebay_results.csv")
        scraper.save_to_json(items, "ebay_results.json")

        # ---- 详情 ----
        if items:
            print(f"\n爬取第一个商品详情: {items[0].item_url}")
            detail = scraper.get_item_detail(items[0].item_url)
            if detail:
                print(f"  标题: {detail.title}")
                print(f"  价格: {detail.price}")
                print(f"  卖家: {detail.seller_name}")

    finally:
        scraper.close()
