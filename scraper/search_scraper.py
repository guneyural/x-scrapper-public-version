"""
X Profile Scraper
- Scrapes tweets, replies, quotes from any Twitter/X profile
- Automatic rate limit handling
- Resume capability
- Thread detection
"""

import os
import json
import time
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from dotenv import load_dotenv
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains

load_dotenv()


class TwitterSearchScraper:
    def __init__(self):
        self.target_username = os.getenv("TARGET_USERNAME")
        if not self.target_username:
            raise ValueError("TARGET_USERNAME environment variable is required. Set it in .env file.")
        self.driver = None
        self.collected_ids = set()
        self.content_hashes = set()  # Duplicate icerik onleme
        self.data_dir = Path(__file__).parent.parent / "data" / "tweets"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.data_dir / "state.json"
        self.output_file = None
        self.tweet_count = 0
        self.start_week = 0
        self._load_state()

    def _load_state(self):
        """Onceki calismayi yukle (resume icin) - AKILLI VERSIYON"""

        # 1. State dosyasi var mi?
        if self.state_file.exists():
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    state = json.load(f)

                self.start_week = state.get("current_week", 0)
                output_filename = state.get("output_file")

                if output_filename:
                    self.output_file = self.data_dir / output_filename
                    if self.output_file.exists():
                        self._load_ids_from_jsonl(self.output_file)
                        print(f"[RESUME] State'den yuklendi:")
                        print(f"   - Hafta: {self.start_week}")
                        print(f"   - Tweet sayisi: {self.tweet_count}")
                        print(f"   - Dosya: {self.output_file.name}")
                        return
            except Exception as e:
                print(f"[UYARI] State okunamadi: {e}")

        # 2. State yok ama JSONL var mi? En son JSONL'i bul
        jsonl_files = list(self.data_dir.glob("tweets_*.jsonl"))
        if jsonl_files:
            # En son degistirilen JSONL'i al
            latest_jsonl = max(jsonl_files, key=lambda f: f.stat().st_mtime)
            self.output_file = latest_jsonl
            self._load_ids_from_jsonl(latest_jsonl)
            self.start_week = 0  # Haftaları baştan tara, ama ID'ler yüklü (duplicate olmaz)
            print(f"[RESUME] Mevcut JSONL bulundu:")
            print(f"   - Tweet sayisi: {self.tweet_count}")
            print(f"   - Dosya: {self.output_file.name}")
            print(f"   - Haftalar baştan taranacak (mevcut tweetler atlanacak)")
            # State'i yeniden oluştur
            self._save_state(0)
            return

        # 3. Hiçbir şey yok, yeni başla
        self.output_file = self.data_dir / f"tweets_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
        print(f"[YENİ] Yeni dosya olusturuldu: {self.output_file.name}")

    def _load_ids_from_jsonl(self, jsonl_path):
        """JSONL dosyasından tweet ID'lerini ve hash'leri yükle"""
        with open(jsonl_path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    tweet = json.loads(line.strip())
                    tweet_id = tweet.get("tweet_id")
                    if tweet_id:
                        self.collected_ids.add(tweet_id)
                    content = tweet.get("content", "")
                    if content:
                        self.content_hashes.add(hash(content.strip()[:200]))
                except:
                    continue
        self.tweet_count = len(self.collected_ids)

    def _save_state(self, current_week):
        """Ilerlemeyi kaydet"""
        state = {
            "current_week": current_week,
            "output_file": self.output_file.name,
            "total_collected": self.tweet_count,
            "last_updated": datetime.now().isoformat()
        }
        with open(self.state_file, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    def setup_driver(self):
        """Undetected Chrome - bypasses bot detection"""
        print("Starting Chrome (undetected mode)...")
        options = uc.ChromeOptions()
        options.add_argument("--no-first-run")
        options.add_argument("--no-service-autorun")
        options.add_argument("--password-store=basic")
        self.driver = uc.Chrome(options=options, use_subprocess=True)
        self.driver.set_page_load_timeout(60)
        print("Chrome started.")

    def login(self):
        """Manual Twitter/X login"""
        print("\n" + "=" * 50)
        print("TWITTER/X LOGIN")
        print("=" * 50)

        self.driver.get("https://x.com/login")
        time.sleep(3)

        print("\nPlease log in to Twitter/X in the browser window.")
        print("Complete any verification if prompted.")
        print("\nPress Enter here after logging in...")
        input()

        print("Login complete!")
        time.sleep(2)
        return True

    def _save_tweet_immediately(self, tweet_data):
        """Her tweet'i aninda JSONL dosyasina kaydet"""
        with open(self.output_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(tweet_data, ensure_ascii=False) + "\n")
        self.tweet_count += 1
        print(f"   [KAYDEDILDI] Tweet #{self.tweet_count}")

    def _has_show_more(self, article):
        """Tweet'te 'Show more' / 'Devamini oku' butonu var mi?"""
        try:
            buttons = article.find_elements(By.CSS_SELECTOR, '[data-testid="tweet-text-show-more-link"]')
            if buttons:
                return True
            # Alternatif kontrol
            for selector in ['span', 'div']:
                elements = article.find_elements(By.CSS_SELECTOR, selector)
                for el in elements:
                    text = el.text.lower()
                    if 'show more' in text or 'devam' in text or 'daha fazla' in text:
                        return True
        except:
            pass
        return False

    def _is_ad(self, article):
        """Reklam mi kontrol et"""
        try:
            text = article.text[:200].lower()
            if "promoted" in text or "sponsorlu" in text or "ad" == text[:2]:
                return True
        except:
            pass
        return False

    def _get_tweet_id(self, article):
        """Tweet ID'sini al"""
        try:
            links = article.find_elements(By.CSS_SELECTOR, 'a[href*="/status/"]')
            for link in links:
                href = link.get_attribute("href") or ""
                if "/status/" in href and "/analytics" not in href and "/photo" not in href:
                    tweet_id = href.split("/status/")[-1].split("?")[0].split("/")[0]
                    if tweet_id.isdigit():
                        return tweet_id
        except:
            pass
        return None

    def _get_basic_content(self, article):
        """Article'dan temel icerik al"""
        try:
            content_el = article.find_element(By.CSS_SELECTOR, '[data-testid="tweetText"]')
            return content_el.text
        except:
            return ""

    def _get_created_at(self, article):
        """Tarih bilgisini al"""
        try:
            time_el = article.find_element(By.TAG_NAME, "time")
            return time_el.get_attribute("datetime")
        except:
            return ""

    def _get_media_urls(self, article):
        """Gorsel URL'lerini al"""
        media_urls = []
        try:
            # Gorseller
            images = article.find_elements(By.CSS_SELECTOR, 'img[src*="pbs.twimg.com/media"]')
            for img in images:
                src = img.get_attribute("src")
                if src:
                    media_urls.append(src)

            # Video thumbnail
            videos = article.find_elements(By.CSS_SELECTOR, 'video')
            for video in videos:
                poster = video.get_attribute("poster")
                if poster:
                    media_urls.append(poster)
        except:
            pass
        return media_urls

    def _get_metric(self, article, metric_type):
        """Metrik degerini al (like, retweet, reply)"""
        try:
            el = article.find_element(By.CSS_SELECTOR, f'[data-testid="{metric_type}"] span')
            text = el.text.strip().replace(",", "").replace(".", "")
            if not text:
                return 0
            if "K" in text or "B" in text:
                return int(float(text.replace("K", "").replace("B", "")) * 1000)
            elif "M" in text:
                return int(float(text.replace("M", "")) * 1000000)
            return int(text) if text.isdigit() else 0
        except:
            return 0

    def _check_tweet_type(self, article):
        """Tweet turunu belirle: original, reply, quote, retweet"""
        try:
            # Retweet kontrolu
            social_context = article.find_elements(By.CSS_SELECTOR, '[data-testid="socialContext"]')
            if social_context:
                text = social_context[0].text.lower()
                if 'retweet' in text or 'repost' in text or 'yeniden' in text:
                    return "retweet"

            # Quote tweet kontrolu (icinde baska tweet var)
            quoted = article.find_elements(By.CSS_SELECTOR, '[data-testid="quoteTweet"]')
            if quoted:
                return "quote"

            # Reply kontrolu
            reply_indicator = article.find_elements(By.CSS_SELECTOR, '[data-testid="tweet"] a[href*="replying_to"]')
            if reply_indicator:
                return "reply"

            # Alternatif reply kontrolu
            reply_text = article.find_elements(By.XPATH, ".//*[contains(text(), 'Replying to') or contains(text(), 'yanıt')]")
            if reply_text:
                return "reply"

        except:
            pass
        return "original"

    def _extract_quote_context(self, article):
        """Quote tweet ise orijinal tweet'i al"""
        try:
            quoted = article.find_element(By.CSS_SELECTOR, '[data-testid="quoteTweet"]')
            if quoted:
                # Quote edilen tweet'in icerigi
                quote_text = quoted.find_element(By.CSS_SELECTOR, '[data-testid="tweetText"]').text
                # Quote edilen kullanici
                quote_author = ""
                try:
                    author_link = quoted.find_element(By.CSS_SELECTOR, 'a[href*="/"]')
                    quote_author = author_link.get_attribute("href").split("/")[-1]
                except:
                    pass
                return {
                    "question": quote_text,
                    "question_author": f"@{quote_author}" if quote_author else "unknown"
                }
        except:
            pass
        return None

    def _get_author_from_article(self, article):
        """Article'dan yazar username'ini cikar"""
        try:
            # Yontem 1: User name link
            user_links = article.find_elements(By.CSS_SELECTOR, 'a[href^="/"][role="link"]')
            for link in user_links:
                href = link.get_attribute("href") or ""
                # /username formatinda olan ilk linki al
                if href.startswith("/") and "/status/" not in href and href.count("/") == 1:
                    return "@" + href.strip("/")

            # Yontem 2: data-testid="User-Name"
            user_name = article.find_element(By.CSS_SELECTOR, '[data-testid="User-Name"] a')
            href = user_name.get_attribute("href")
            if href:
                return "@" + href.split("/")[-1]
        except:
            pass
        return "@unknown"

    def _get_tweet_detail(self, tweet_id, search_url):
        """
        Tweet detay sayfasina git, tam icerik ve reply context al, GERI DON
        Yeni mantik: Tweet ID ile doğru tweet'i bul
        """
        detail_url = f"https://x.com/{self.target_username}/status/{tweet_id}"

        print(f"   -> Detay sayfasina gidiliyor: {tweet_id}")
        self.driver.get(detail_url)
        time.sleep(4)

        full_content = ""
        reply_context = None

        try:
            # Tweet detay sayfasindaki tum tweet'ler
            articles = self.driver.find_elements(By.CSS_SELECTOR, 'article[data-testid="tweet"]')

            # Her article'i kontrol et, tweet_id ile eslesen'i bul
            for i, art in enumerate(articles):
                try:
                    # Tweet icerigini al
                    text_el = art.find_element(By.CSS_SELECTOR, '[data-testid="tweetText"]')
                    art_content = text_el.text

                    # Bu article'daki tweet URL'lerini kontrol et
                    links = art.find_elements(By.CSS_SELECTOR, 'a[href*="/status/"]')
                    found_target = False

                    for link in links:
                        href = link.get_attribute("href") or ""
                        if tweet_id in href:
                            # BU HEDEF TWEET!
                            full_content = art_content
                            found_target = True

                            # Ustundeki tweet reply context olabilir
                            if i > 0:
                                prev_art = articles[i - 1]
                                try:
                                    prev_content = prev_art.find_element(By.CSS_SELECTOR, '[data-testid="tweetText"]').text
                                    prev_author = self._get_author_from_article(prev_art)
                                    reply_context = {
                                        "question": prev_content,
                                        "question_author": prev_author
                                    }
                                    print(f"   [CONTEXT] Soru: {prev_content[:50]}... (@{prev_author})")
                                except Exception as ctx_err:
                                    print(f"   [CONTEXT] Alinamadi: {ctx_err}")
                            break
                    if found_target:
                        break
                except:
                    continue
        except Exception as e:
            print(f"   [ERROR] Detay sayfasi hatasi: {e}")

        # KRITIK: Arama sayfasina GERI DON
        print(f"   <- Arama sayfasina geri donuluyor...")
        self.driver.get(search_url)
        time.sleep(5)

        return full_content, reply_context

    def _is_from_target_user(self, article):
        """Bu article hedef kullaniciya mi ait?"""
        try:
            # Tweet'in yazarini bul
            author = self._get_author_from_article(article)
            # @username or username format
            target_lower = self.target_username.lower()
            author_lower = author.lower().replace("@", "")
            return author_lower == target_lower
        except:
            return False

    def search_date_range(self, since_date, until_date):
        """
        Belirli tarih araligindaki tweet'leri ara
        2 FAZLI YAKLASIM: Detay sayfasina GITME, sadece temel veri topla
        """
        query = f"from:{self.target_username} since:{since_date} until:{until_date}"
        search_url = f"https://x.com/search?q={query}&f=live"

        print(f"\n{'=' * 60}")
        print(f"TARIH ARALIGI: {since_date} - {until_date}")
        print(f"URL: {search_url}")
        print("=" * 60)

        self.driver.get(search_url)
        time.sleep(8)

        page_tweets = 0
        no_new_count = 0
        tweets_needing_context = []  # Sonra zenginlestirilecek tweet ID'leri

        for page in range(30):  # Max 30 scroll per date range
            print(f"\n[Sayfa {page + 1}]")

            articles = self.driver.find_elements(By.CSS_SELECTOR, 'article[data-testid="tweet"]')
            print(f"   Bulunan article sayisi: {len(articles)}")

            # DEBUG: Her article icin detayli log
            for idx, article in enumerate(articles):
                try:
                    # 1. Reklam kontrolu
                    if self._is_ad(article):
                        print(f"   [SKIP-{idx}] Reklam")
                        continue

                    # 2. Tweet ID kontrolu
                    tweet_id = self._get_tweet_id(article)
                    if not tweet_id:
                        print(f"   [SKIP-{idx}] Tweet ID alinamadi")
                        continue

                    if tweet_id in self.collected_ids:
                        # Sessiz skip - cok fazla log olmasin
                        continue

                    # 3. Hedef kullanici kontrolu
                    if not self._is_from_target_user(article):
                        print(f"   [SKIP-{idx}] ID={tweet_id[:8]}... Baska kullanici")
                        continue

                    self.collected_ids.add(tweet_id)

                    # 4. Icerik kontrolu
                    content = self._get_basic_content(article)
                    if not content.strip():
                        print(f"   [SKIP-{idx}] ID={tweet_id[:8]}... Icerik bos (media-only?)")
                        continue

                    # 5. Duplicate hash kontrolu
                    content_hash = hash(content.strip()[:200])
                    if content_hash in self.content_hashes:
                        print(f"   [SKIP-{idx}] ID={tweet_id[:8]}... Duplicate hash")
                        continue
                    self.content_hashes.add(content_hash)

                    # Temel bilgileri topla
                    created_at = self._get_created_at(article)
                    media_urls = self._get_media_urls(article)
                    tweet_type = self._check_tweet_type(article)
                    likes = self._get_metric(article, "like")
                    retweets = self._get_metric(article, "retweet")
                    replies_count = self._get_metric(article, "reply")

                    # Context - sadece quote tweet icin article'dan al
                    # Reply context icin detay sayfasina GITME (sonra yapilacak)
                    context = None
                    if tweet_type == "quote":
                        quote_ctx = self._extract_quote_context(article)
                        if quote_ctx:
                            context = quote_ctx
                            context["answer"] = content

                    # Tweet verisini olustur
                    tweet_data = {
                        "tweet_id": tweet_id,
                        "content": content,
                        "created_at": created_at,
                        "likes": likes,
                        "retweets": retweets,
                        "replies": replies_count,
                        "url": f"https://x.com/{self.target_username}/status/{tweet_id}",
                        "media_urls": media_urls,
                        "type": tweet_type,
                        "context": context,
                        "needs_context": tweet_type == "reply"  # Sonra zenginlestirilecek
                    }

                    # Aninda kaydet
                    self._save_tweet_immediately(tweet_data)
                    page_tweets += 1

                    # Reply ise sonra context alinacak listeye ekle
                    if tweet_type == "reply":
                        tweets_needing_context.append(tweet_id)

                    # Loglama
                    preview = content[:50].replace('\n', ' ')
                    print(f"   [{tweet_type.upper()}] {preview}...")

                except Exception as e:
                    print(f"   [ERROR-{idx}] {type(e).__name__}: {e}")
                    continue

            # Scroll
            ActionChains(self.driver).send_keys(Keys.END).perform()
            scroll_wait = random.uniform(10, 18)
            print(f"\n   Scroll bekleme: {scroll_wait:.1f}s")
            time.sleep(scroll_wait)

            # ÖNCE rate limit kontrolü (sorry, something went wrong, vs.)
            if self._is_rate_limited():
                print(f"\n[RATE LIMIT] 30 dakika bekleniyor...")
                self._notify_user("Rate limit! 30 dk bekleme basladi.")
                time.sleep(30 * 60)  # 30 dakika
                no_new_count = 0  # Reset
                continue  # Aynı sayfayı tekrar dene

            # SONRA normal "içerik yok" kontrolü
            new_articles = self.driver.find_elements(By.CSS_SELECTOR, 'article[data-testid="tweet"]')
            if len(new_articles) == len(articles):
                no_new_count += 1
                if no_new_count >= 3:
                    print("   Daha fazla icerik yok, sonraki haftaya geciliyor...")
                    break
            else:
                no_new_count = 0

        print(f"\n   Bu aralikta toplam: {page_tweets} tweet")
        print(f"   Context bekleyen reply: {len(tweets_needing_context)}")

        # NOT: Enrichment artik ayri komutla yapiliyor (run_enrichment_only)
        return page_tweets

    def _enrich_replies_with_context(self, tweet_ids):
        """
        FAZ 2: Reply tweet'lerin context'lerini al
        Her tweet icin detay sayfasina git, orijinal tweet'i bul
        """
        print(f"\n   --- CONTEXT ZENGINLESTIRME FAZI ---")
        print(f"   {len(tweet_ids)} reply icin context alinacak...")

        enriched_count = 0
        context_data = {}  # tweet_id -> context

        for i, tweet_id in enumerate(tweet_ids):
            try:
                print(f"   [{i+1}/{len(tweet_ids)}] {tweet_id[:12]}...", end=" ")

                detail_url = f"https://x.com/{self.target_username}/status/{tweet_id}"
                self.driver.get(detail_url)
                time.sleep(5)  # Rate limit korumasi

                # Detay sayfasindaki article'lari bul
                articles = self.driver.find_elements(By.CSS_SELECTOR, 'article[data-testid="tweet"]')

                context = None
                for idx, art in enumerate(articles):
                    try:
                        # Bu article hedef tweet mi?
                        links = art.find_elements(By.CSS_SELECTOR, 'a[href*="/status/"]')
                        is_target = any(tweet_id in (link.get_attribute("href") or "") for link in links)

                        if is_target and idx > 0:
                            # Ustundeki article = reply'lanan tweet
                            prev_art = articles[idx - 1]
                            prev_content = prev_art.find_element(By.CSS_SELECTOR, '[data-testid="tweetText"]').text
                            prev_author = self._get_author_from_article(prev_art)

                            context = {
                                "question": prev_content,
                                "question_author": prev_author
                            }
                            break
                    except:
                        continue

                if context:
                    context_data[tweet_id] = context
                    enriched_count += 1
                    print(f"OK - {context['question'][:30]}...")
                else:
                    # Rate limit olabilir - 10 dakika bekle ve tekrar dene
                    print("RETRY - context bulunamadi, 10 dk bekleniyor...")
                    time.sleep(600)  # 10 dakika

                    # Tekrar dene
                    self.driver.get(detail_url)
                    time.sleep(5)
                    articles = self.driver.find_elements(By.CSS_SELECTOR, 'article[data-testid="tweet"]')

                    for idx, art in enumerate(articles):
                        try:
                            links = art.find_elements(By.CSS_SELECTOR, 'a[href*="/status/"]')
                            is_target = any(tweet_id in (link.get_attribute("href") or "") for link in links)
                            if is_target and idx > 0:
                                prev_art = articles[idx - 1]
                                prev_content = prev_art.find_element(By.CSS_SELECTOR, '[data-testid="tweetText"]').text
                                prev_author = self._get_author_from_article(prev_art)
                                context = {"question": prev_content, "question_author": prev_author}
                                break
                        except:
                            continue

                    if context:
                        context_data[tweet_id] = context
                        enriched_count += 1
                        print(f"   RETRY OK - {context['question'][:30]}...")
                    else:
                        # 2. deneme - 30 dakika bekle
                        print("   RETRY 2 - hala yok, 30 dk bekleniyor...")
                        time.sleep(1800)  # 30 dakika

                        self.driver.get(detail_url)
                        time.sleep(5)
                        articles = self.driver.find_elements(By.CSS_SELECTOR, 'article[data-testid="tweet"]')

                        for idx, art in enumerate(articles):
                            try:
                                links = art.find_elements(By.CSS_SELECTOR, 'a[href*="/status/"]')
                                is_target = any(tweet_id in (link.get_attribute("href") or "") for link in links)
                                if is_target and idx > 0:
                                    prev_art = articles[idx - 1]
                                    prev_content = prev_art.find_element(By.CSS_SELECTOR, '[data-testid="tweetText"]').text
                                    prev_author = self._get_author_from_article(prev_art)
                                    context = {"question": prev_content, "question_author": prev_author}
                                    break
                            except:
                                continue

                        if context:
                            context_data[tweet_id] = context
                            enriched_count += 1
                            print(f"   RETRY 2 OK - {context['question'][:30]}...")
                        else:
                            print("   SKIP - 40 dk sonra hala context yok, atlaniyor")

                # Rate limit - her 10 tweet'te 1 dakika dinlen
                if (i + 1) % 10 == 0:
                    print(f"\n   [RATE LIMIT] 60 saniye bekleniyor...")
                    time.sleep(60)

            except Exception as e:
                print(f"ERROR - {e}")
                continue

        # JSONL dosyasini guncelle
        if context_data:
            self._update_jsonl_with_context(context_data)

        print(f"\n   Context eklenen: {enriched_count}/{len(tweet_ids)}")

    def _update_jsonl_with_context(self, context_data):
        """JSONL dosyasindaki tweet'lere context ekle"""
        if not context_data:
            return

        # Mevcut JSONL'i oku
        tweets = []
        with open(self.output_file, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    tweets.append(json.loads(line.strip()))
                except:
                    continue

        # Context'leri ekle
        updated = 0
        for tweet in tweets:
            tweet_id = tweet.get("tweet_id")
            if tweet_id in context_data:
                ctx = context_data[tweet_id]
                ctx["answer"] = tweet.get("content", "")
                tweet["context"] = ctx
                tweet["needs_context"] = False
                updated += 1

        # Dosyayi yeniden yaz
        with open(self.output_file, "w", encoding="utf-8") as f:
            for tweet in tweets:
                f.write(json.dumps(tweet, ensure_ascii=False) + "\n")

        print(f"   JSONL guncellendi: {updated} tweet")

    def scrape_by_week(self, weeks_back=26):
        """Haftalara gore parcalayarak scrape et (6 ay = 26 hafta)"""
        print(f"\n{'#' * 60}")
        if self.start_week > 0:
            print(f"# HAFTA {self.start_week}'DEN DEVAM EDILIYOR")
        print(f"# SON {weeks_back} HAFTANIN TWEETLERI TARANACAK")
        print(f"# Cikis dosyasi: {self.output_file}")
        print(f"{'#' * 60}")

        end_date = datetime.now()

        for week in range(self.start_week, weeks_back):
            week_end = end_date - timedelta(weeks=week)
            week_start = end_date - timedelta(weeks=week + 1)

            since = week_start.strftime("%Y-%m-%d")
            until = week_end.strftime("%Y-%m-%d")

            print(f"\n[HAFTA {week + 1}/{weeks_back}]")
            self.search_date_range(since, until)

            # Her hafta sonunda state kaydet
            self._save_state(week + 1)

            # Haftalar arasi bekleme (rate limit korumasi)
            if week < weeks_back - 1:
                wait_time = random.randint(60, 120)
                print(f"\n{'*' * 40}")
                print(f"Hafta arasi bekleme: {wait_time} saniye")
                print(f"{'*' * 40}")
                for remaining in range(wait_time, 0, -20):
                    print(f"   {remaining}s kaldi...")
                    time.sleep(min(20, remaining))

        print(f"\n{'=' * 60}")
        print(f"TAMAMLANDI!")
        print(f"Toplam tweet: {self.tweet_count}")
        print(f"Dosya: {self.output_file}")
        print(f"Devam etmek icin ayni komutu weeks_back artirarak calistir")
        print(f"{'=' * 60}")

    def run(self, weeks_back=26):
        try:
            self.setup_driver()
            self.login()
            self.scrape_by_week(weeks_back=weeks_back)
            return self.output_file
        except Exception as e:
            print(f"HATA: {e}")
            import traceback
            traceback.print_exc()
            return None
        finally:
            if self.driver:
                self.driver.quit()

    # ========================================
    # YENİ: Ayrık Collection ve Enrichment
    # ========================================

    def run_full(self, weeks_back=26):
        """Tek komut: Önce bekleyenleri retry, sonra topla, sonra enrichment"""
        try:
            self.setup_driver()
            self.login()

            # AŞAMA 0: Mevcut bekleyen reply'ları retry et
            self._retry_pending_enrichments()

            # AŞAMA 1: Tüm haftaları tara (her zaman baştan, eksikleri yakala)
            self.start_week = 0  # Her çalıştırmada baştan tara
            print(f"\n{'#' * 60}")
            print("# AŞAMA 1: TEMEL VERİ TOPLAMA")
            print(f"# (Mevcut {len(self.collected_ids)} tweet atlanacak)")
            print(f"{'#' * 60}")
            self.scrape_by_week(weeks_back=weeks_back)

            # AŞAMA 2: Yeni reply'ların enrichment'ı
            print(f"\n{'#' * 60}")
            print("# AŞAMA 2: YENİ REPLY ENRICHMENT")
            print(f"{'#' * 60}")
            self._run_enrichment_pass()

            print(f"\n{'=' * 60}")
            print("TÜM İŞLEMLER TAMAMLANDI!")
            print(f"Dosya: {self.output_file}")
            print(f"{'=' * 60}")

            return self.output_file

        except Exception as e:
            print(f"HATA: {e}")
            import traceback
            traceback.print_exc()
            return None
        finally:
            if self.driver:
                self.driver.quit()

    def run_collection_only(self, weeks_back=26):
        """Sadece temel veri topla, enrichment YAPMA"""
        try:
            self.setup_driver()
            self.login()
            self.scrape_by_week(weeks_back=weeks_back)
            print(f"\n{'=' * 60}")
            print("COLLECTION TAMAMLANDI!")
            print(f"Enrichment icin: run_enrichment_only()")
            print(f"{'=' * 60}")
            return self.output_file
        except Exception as e:
            print(f"HATA: {e}")
            import traceback
            traceback.print_exc()
            return None
        finally:
            if self.driver:
                self.driver.quit()

    def run_enrichment_only(self):
        """Mevcut JSONL'deki reply'lari enrichment et (rate limit korumali)"""
        try:
            # Output file'i bul
            self._load_state()
            if not self.output_file or not self.output_file.exists():
                # En son JSONL'i bul
                jsonl_files = list(self.data_dir.glob("tweets_*.jsonl"))
                if not jsonl_files:
                    print("HATA: Enrichment icin JSONL dosyasi bulunamadi!")
                    return None
                self.output_file = max(jsonl_files, key=lambda f: f.stat().st_mtime)

            print(f"\n{'=' * 60}")
            print("ENRICHMENT MODU")
            print(f"Dosya: {self.output_file}")
            print(f"{'=' * 60}")

            # needs_context: true olan tweet'leri bul
            replies = self._get_unenriched_replies()
            if not replies:
                print("Enrichment bekleyen reply yok!")
                return self.output_file

            print(f"Enrichment bekleyen: {len(replies)} reply")

            # Enrichment state yukle
            enrichment_state = self._load_enrichment_state()
            start_idx = enrichment_state.get("last_enriched_index", 0)

            if start_idx > 0:
                print(f"Kaldigi yerden devam: {start_idx}/{len(replies)}")

            self.setup_driver()
            self.login()
            self._smart_enrich(replies, start_idx)

            return self.output_file

        except Exception as e:
            print(f"HATA: {e}")
            import traceback
            traceback.print_exc()
            return None
        finally:
            if self.driver:
                self.driver.quit()

    def _get_unenriched_replies(self):
        """JSONL'den enrichment bekleyenleri getir (kalıcı skip edilenler hariç)"""
        replies = []
        with open(self.output_file, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    tweet = json.loads(line.strip())
                    # Kalıcı skip edilmişse ATLA
                    if tweet.get("skipped_reason"):
                        continue
                    # needs_context=true VEYA (reply ve context=null)
                    if tweet.get("needs_context") and tweet.get("type") == "reply":
                        replies.append(tweet["tweet_id"])
                    elif tweet.get("type") == "reply" and tweet.get("context") is None:
                        replies.append(tweet["tweet_id"])
                except:
                    continue
        return replies

    def _load_enrichment_state(self):
        """Enrichment state dosyasini yukle"""
        state_file = self.data_dir / "enrichment_state.json"
        if state_file.exists():
            return json.loads(state_file.read_text())
        return {}

    def _save_enrichment_state(self, idx, total, consecutive_429):
        """Enrichment state kaydet"""
        state_file = self.data_dir / "enrichment_state.json"
        state = {
            "last_enriched_index": idx,
            "total_replies": total,
            "consecutive_429_count": consecutive_429,
            "output_file": str(self.output_file),
            "last_updated": datetime.now().isoformat()
        }
        state_file.write_text(json.dumps(state, indent=2))

    def _get_backoff_time(self, consecutive_429):
        """429 sayisina gore bekleme suresi"""
        backoff = {
            1: 15 * 60,   # 15 dakika
            2: 30 * 60,   # 30 dakika
            3: 60 * 60,   # 1 saat
        }
        return backoff.get(consecutive_429, None)  # 4+ = dur

    def _is_rate_limited(self):
        """Sayfa rate limit'e mi takıldı? Spesifik pattern kontrolü."""
        page_source = self.driver.page_source.lower()

        # Kesin rate limit pattern'leri
        definite_patterns = [
            "rate limit",
            "something went wrong",
            "this page isn't available",
            "page isn't available",
        ]

        for pattern in definite_patterns:
            if pattern in page_source:
                print(f"   [RATE LIMIT DETECTED] Pattern: '{pattern}'")
                return True

        # "sorry" + "try again" birlikte olmalı (tek başına false positive verir)
        if "sorry" in page_source and "try again" in page_source:
            print(f"   [RATE LIMIT DETECTED] Pattern: 'sorry + try again'")
            return True

        # Boş sayfa kontrolü (article yok ama login durumu aktif)
        articles = self.driver.find_elements(By.CSS_SELECTOR, 'article[data-testid="tweet"]')
        if len(articles) == 0 and self._is_logged_in():
            print(f"   [RATE LIMIT DETECTED] Boş sayfa!")
            return True

        return False

    def _is_logged_in(self):
        """Hala giriş yapılı mı kontrol et"""
        try:
            # Tweet compose butonu varsa giriş yapılı
            compose = self.driver.find_elements(By.CSS_SELECTOR, 'a[data-testid="SideNav_NewTweet_Button"]')
            return len(compose) > 0
        except:
            return False

    def _notify_user(self, message):
        """macOS notification + ses"""
        import subprocess
        try:
            # macOS notification with sound
            subprocess.run([
                "osascript", "-e",
                f'display notification "{message}" with title "Hurricane Scraper" sound name "Glass"'
            ], check=False)
        except:
            pass
        print(f"\n🔔 UYARI: {message}")

    def _smart_enrich(self, replies, start_idx=0):
        """Akilli rate limit yonetimi ile enrichment"""
        consecutive_429 = 0
        enriched_count = 0

        print(f"\n--- SMART ENRICHMENT BASLADI ---")

        for i, tweet_id in enumerate(replies[start_idx:], start=start_idx):
            print(f"[{i+1}/{len(replies)}] {tweet_id[:12]}...", end=" ")

            try:
                detail_url = f"https://x.com/{self.target_username}/status/{tweet_id}"
                self.driver.get(detail_url)
                time.sleep(5)

                # 429 kontrolu - sayfa iceriginde rate limit mesaji var mi?
                page_source = self.driver.page_source.lower()
                if "rate limit" in page_source or "try again" in page_source:
                    consecutive_429 += 1
                    wait_time = self._get_backoff_time(consecutive_429)

                    if wait_time is None:
                        print(f"\n[STOP] 4x 429 - yarin devam et")
                        self._save_enrichment_state(i, len(replies), consecutive_429)
                        break

                    print(f"\n[429 #{consecutive_429}] {wait_time//60} dakika bekleniyor...")
                    time.sleep(wait_time)
                    # Bu tweet'i tekrar dene
                    self.driver.get(detail_url)
                    time.sleep(5)

                consecutive_429 = 0  # Basarili - reset

                # Context cikar
                context = self._extract_context_from_page(tweet_id)
                if context:
                    self._update_single_tweet_context(tweet_id, context)
                    enriched_count += 1
                    print(f"OK - {context['question'][:30]}...")
                else:
                    print(f"SKIP - context yok")

                # Her 30'da 2 dakika dinlen
                if (i + 1) % 30 == 0:
                    print(f"\n[PAUSE] 2 dakika dinlenme...")
                    time.sleep(120)

                # Her basarida state kaydet
                self._save_enrichment_state(i + 1, len(replies), 0)

            except Exception as e:
                print(f"ERROR - {e}")
                self._save_enrichment_state(i, len(replies), consecutive_429)
                continue

        print(f"\n--- ENRICHMENT TAMAMLANDI ---")
        print(f"Islenen: {enriched_count}/{len(replies) - start_idx}")

        # NOT: State artık silinmiyor, her çalıştırmada needs_context: true olanlar retry edilecek

    def _extract_context_from_page(self, tweet_id):
        """Detay sayfasından reply context veya thread context çıkar"""
        try:
            articles = self.driver.find_elements(By.CSS_SELECTOR, 'article[data-testid="tweet"]')

            for idx, art in enumerate(articles):
                try:
                    # Bu article hedef tweet mi?
                    links = art.find_elements(By.CSS_SELECTOR, 'a[href*="/status/"]')
                    is_target = any(tweet_id in (link.get_attribute("href") or "") for link in links)

                    if is_target and idx > 0:
                        # Ustundeki article = reply'lanan tweet
                        prev_art = articles[idx - 1]
                        prev_content = prev_art.find_element(By.CSS_SELECTOR, '[data-testid="tweetText"]').text
                        prev_author = self._get_author_from_article(prev_art)

                        # Thread mi yoksa Q&A mı?
                        is_thread = prev_author.lower().replace("@", "") == self.target_username.lower()

                        if is_thread:
                            return {
                                "type": "thread",
                                "thread_parent": prev_content,
                                "thread_author": prev_author
                            }
                        else:
                            return {
                                "type": "qa",
                                "question": prev_content,
                                "question_author": prev_author
                            }
                except:
                    continue
        except:
            pass
        return None

    def _update_single_tweet_context(self, tweet_id, context):
        """Tek bir tweet'in context'ini guncelle"""
        tweets = []
        with open(self.output_file, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    tweets.append(json.loads(line.strip()))
                except:
                    continue

        for tweet in tweets:
            if tweet["tweet_id"] == tweet_id:
                context["answer"] = tweet.get("content", "")
                tweet["context"] = context
                tweet["needs_context"] = False

                # Thread ise type'ı güncelle
                if context.get("type") == "thread":
                    tweet["type"] = "thread"
                break

        with open(self.output_file, "w", encoding="utf-8") as f:
            for tweet in tweets:
                f.write(json.dumps(tweet, ensure_ascii=False) + "\n")

    def _increment_enrichment_attempts(self, tweet_id):
        """Tweet'in enrichment deneme sayısını artır ve döndür"""
        tweets = []
        current_attempts = 0
        with open(self.output_file, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    tweets.append(json.loads(line.strip()))
                except:
                    continue

        for tweet in tweets:
            if tweet["tweet_id"] == tweet_id:
                current_attempts = tweet.get("enrichment_attempts", 0) + 1
                tweet["enrichment_attempts"] = current_attempts
                break

        with open(self.output_file, "w", encoding="utf-8") as f:
            for tweet in tweets:
                f.write(json.dumps(tweet, ensure_ascii=False) + "\n")

        return current_attempts

    def _mark_permanently_skipped(self, tweet_id):
        """Tweet'i kalıcı olarak atla (silinmiş, fotoğraf vs.)"""
        tweets = []
        with open(self.output_file, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    tweets.append(json.loads(line.strip()))
                except:
                    continue

        for tweet in tweets:
            if tweet["tweet_id"] == tweet_id:
                tweet["needs_context"] = False
                tweet["context"] = None
                tweet["skipped_reason"] = "no_context_after_2_attempts"
                break

        with open(self.output_file, "w", encoding="utf-8") as f:
            for tweet in tweets:
                f.write(json.dumps(tweet, ensure_ascii=False) + "\n")

    # ========================================
    # YENİ: Pending Retry Sistemi
    # ========================================

    def _retry_pending_enrichments(self):
        """Mevcut JSONL'deki needs_context: true olanları retry et"""
        # JSONL dosyasını bul
        self._load_state()
        if not self.output_file or not self.output_file.exists():
            jsonl_files = list(self.data_dir.glob("tweets_*.jsonl"))
            if not jsonl_files:
                print("\nRetry edilecek JSONL yok, devam...")
                return
            self.output_file = max(jsonl_files, key=lambda f: f.stat().st_mtime)

        pending = self._get_unenriched_replies()
        if not pending:
            print("\nRetry edilecek pending reply yok, devam...")
            return

        print(f"\n{'#' * 60}")
        print("# AŞAMA 0: PENDING ENRICHMENT RETRY")
        print(f"# {len(pending)} reply bekliyor")
        print(f"{'#' * 60}")

        self._smart_enrich_no_index(pending)

    def _run_enrichment_pass(self):
        """Yeni eklenen reply'ları enrichment et"""
        pending = self._get_unenriched_replies()
        if not pending:
            print("Enrichment bekleyen reply yok!")
            return

        print(f"Enrichment bekleyen: {len(pending)} reply")
        self._smart_enrich_no_index(pending)

    def _smart_enrich_no_index(self, reply_ids):
        """
        Index kullanmadan enrichment yap.
        Her seferinde TÜM needs_context: true olanları dener.
        429'da durur, sonraki çalıştırmada BAŞTAN dener.
        """
        consecutive_429 = 0
        enriched_count = 0
        skipped_count = 0

        print(f"\n--- ENRICHMENT BASLADI ({len(reply_ids)} reply) ---")

        for i, tweet_id in enumerate(reply_ids):
            print(f"[{i+1}/{len(reply_ids)}] {tweet_id[:12]}...", end=" ")

            try:
                self.driver.get(f"https://x.com/{self.target_username}/status/{tweet_id}")
                time.sleep(5)

                # Rate limit kontrolü (genişletilmiş pattern'ler)
                if self._is_rate_limited():
                    consecutive_429 += 1
                    wait_time = self._get_backoff_time(consecutive_429)

                    if wait_time is None:
                        print(f"\n[STOP] 4x rate limit - bu tur durduruluyor")
                        print(f"Kalan {len(reply_ids) - i} reply sonraki çalıştırmada denenecek")
                        self._notify_user("Enrichment durduruldu! 4x rate limit.")
                        break

                    print(f"\n[RATE LIMIT #{consecutive_429}] {wait_time//60} dk bekleniyor...")
                    self._notify_user(f"Rate limit #{consecutive_429}! {wait_time//60} dk bekleme.")
                    time.sleep(wait_time)
                    # Bu tweet'i tekrar dene
                    self.driver.get(f"https://x.com/{self.target_username}/status/{tweet_id}")
                    time.sleep(5)

                    # Tekrar rate limit kontrolü
                    if self._is_rate_limited():
                        print(f"Hala rate limit, atlaniyor...")
                        skipped_count += 1
                        continue

                # Context çıkar
                context = self._extract_context_from_page(tweet_id)
                if context:
                    self._update_single_tweet_context(tweet_id, context)
                    enriched_count += 1
                    consecutive_429 = 0  # Başarılı - reset
                    ctx_type = context.get("type", "qa")
                    preview = context.get("thread_parent", context.get("question", ""))[:30]
                    print(f"OK [{ctx_type.upper()}] - {preview}...")
                else:
                    # Retry sayısını artır, 2 denemeden sonra kalıcı skip
                    attempts = self._increment_enrichment_attempts(tweet_id)
                    if attempts >= 2:
                        self._mark_permanently_skipped(tweet_id)
                        skipped_count += 1
                        print(f"SKIP (2x denendi, kalıcı olarak atlandı)")
                    else:
                        skipped_count += 1
                        print(f"SKIP (deneme {attempts}/2)")

                # Her 30'da dinlen
                if (i + 1) % 30 == 0:
                    print(f"\n[PAUSE] 2 dk dinlenme...")
                    time.sleep(120)

            except Exception as e:
                print(f"ERROR - {e}")
                skipped_count += 1
                continue

        print(f"\n--- ENRICHMENT TAMAMLANDI ---")
        print(f"Basarili: {enriched_count}")
        print(f"Atlanan: {skipped_count}")

        # Kalan pending sayısını göster
        remaining = self._get_unenriched_replies()
        if remaining:
            print(f"Kalan pending: {len(remaining)} (sonraki çalıştırmada denenecek)")


if __name__ == "__main__":
    scraper = TwitterSearchScraper()
    output = scraper.run(weeks_back=26)
    if output:
        print(f"\nBitti! Dosya: {output}")
