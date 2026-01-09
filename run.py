#!/usr/bin/env python3
"""
Hurricane AI - Twitter Scraper
Tek komutla calistir: python3 run.py
"""

from scraper.search_scraper import TwitterSearchScraper

if __name__ == "__main__":
    scraper = TwitterSearchScraper()
    scraper.run_full(weeks_back=26)
