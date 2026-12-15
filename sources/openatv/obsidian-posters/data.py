# -*- coding: utf-8 -*-
# Obsidian Posters: everything that needs no enigma2 (title cleanup, skip rules, cache, rate limit), testable on a PC.
import hashlib
import json
import os
import re
import time

LOG_FILE = "/tmp/ObsidianPosters.log"
FOLDER = "obsidian-posters"  # the app's own folder on the chosen drive: nothing is written anywhere else
INDEX = "index.json"
MISS_HOURS = 24  # a title without a poster is not searched again for this long


def log(msg):
	try:
		if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 200000:
			os.remove(LOG_FILE)
		with open(LOG_FILE, "a") as f:
			f.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))
	except Exception:
		pass


# ---------------------------------------------------------------- titles
PREFIXES = re.compile(r"^\s*(live|new|nouveau|neu|premiere|première|exclusive|exclusif|film|movie|cinéma|cinema|série|serie|series)\s*[:\-|]\s*", re.I)
EPISODE = re.compile(r"\s*(\d{1,4}\.\s*(bölüm|folge|teil|épisode|episode)\b.*$|\(?\s*s\d{1,2}\s*e\d{1,3}(\s*-\s*(e?\d{1,3}))?\s*\)?|\(?\s*\d{1,2}x\d{1,3}\s*\)?|\b(ep|épisode|episode|folge|teil|part|bölüm)\.?\s*\d+.*$)", re.I)
TAIL = re.compile(r"\s*(\((\d{4}|hd|uhd|4k|vo|vost|vostfr|omu|ov)\)|\[[^\]]*\]|\b(hd|uhd|4k)\b)\s*$", re.I)
YEAR = re.compile(r"\((19\d{2}|20\d{2})\)")


def cleanTitle(title):
	"""The searchable part of an EPG title: no 'Live:' prefix, episode numbers, (HD), [tags] or trailing year."""
	t = (title or "").replace("\x86", "").replace("\x87", "").strip()
	t = PREFIXES.sub("", t)
	t = EPISODE.sub("", t)
	for _ in range(3):
		t = TAIL.sub("", t)
	t = re.sub(r"\s+", " ", t).strip(" -:|.,")
	return t


def titleYear(title):
	m = YEAR.search(title or "")
	return int(m.group(1)) if m else None


def key(title):
	"""File name of a title: a hash, never EPG text (titles can hold '/', '..' or any character)."""
	norm = cleanTitle(title).lower()
	if any(ord(c) > 127 for c in norm):
		# Retire positive and negative matches from the old ASCII-only matcher.
		# Old files remain subject to normal cache trimming.
		norm = "unicode-v2:" + norm
	return hashlib.md5(norm.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- what is worth a search
# DVB content nibble (high 4 bits of the genre byte): 1 movie, 2 news, 3 show, 4 sport, 5 children, 6 music,
# 7 arts, 8 social, 9 education/science (documentaries), 10 leisure
GENRE_MOVIE, GENRE_NEWS, GENRE_SHOW, GENRE_SPORT, GENRE_KIDS, GENRE_DOC = 1, 2, 3, 4, 5, 9
# children's channels: their titles often equal an unrelated film's ("Go for It!" on KiKA -> a 1983 action film)
KIDS_CHANNELS = re.compile(r"kika|disney|nick|cartoon|boomerang|junior|baby|kids|toggo|gulli|piwi|tiji|canal j|minimax|cbeebies|cbbc|clan|rai yoyo|rai gulp|super rtl|duck|çocuk|cocuk|minika|trt çocuk|spacetoon|jeem|majid", re.I)
SKIP_WORDS = re.compile(r"\b(news|nachrichten|journal|jt|info|infos|actualit|météo|meteo|weather|wetter|hava durumu|haber|"
	r"tagesschau|heute|telegiornale|tg\d?|noticias|telediario|nieuws|"
	r"match|ligue|league|liga|bundesliga|serie a|cup|coupe|pokal|grand prix|gp|live|direct|en direct|canlı|"
	r"teleshopping|téléachat|shopping|werbung|publicité|advert|"
	r"magazine|magazin|talk|show|quiz|loto|lotto|tirage)\b", re.I)


def worthSearch(title, genre=None, types=("movie", "tv", "doc"), channel=""):
	"""False for news, sport, shopping, talk and children's programmes (no or wrong posters), short titles and genres
	the user turned off."""
	clean = cleanTitle(title)
	if len(clean) < 3:
		return False
	if channel and KIDS_CHANNELS.search(channel):
		return False
	if genre in (GENRE_NEWS, GENRE_SPORT, GENRE_KIDS):
		return False
	if genre == GENRE_MOVIE and "movie" not in types:
		return False
	if genre == GENRE_DOC and "doc" not in types:
		return False
	if SKIP_WORDS.search(clean) and genre not in (GENRE_MOVIE, GENRE_DOC):
		return False
	return True


# ---------------------------------------------------------------- cache (index + images in the own folder)
class Cache(object):
	"""index.json: {key: {"t": title, "f": file or "", "y": year, "r": rating, "n": name, "a": last use,
	"bp": TMDB backdrop path or "", "b": backdrop file ("<key>b.jpg") or "" when TMDB has none}}.
	A missing poster is kept as "f": "" until MISS_HOURS have passed."""

	def __init__(self, folder):
		self.folder = folder
		self.items = {}
		self.total = None  # bytes of our posters, known after the first trim() scan, then kept up to date
		self.dirty = False  # index changed since the last save()
		try:
			with open(os.path.join(folder, INDEX)) as f:
				items = json.load(f)
			if isinstance(items, dict):
				self.items = items
		except Exception:
			pass

	def get(self, k, now=None):
		item = self.items.get(k)
		if not item:
			return None
		now = now or time.time()
		if not item.get("f"):
			if now - item.get("a", 0) > MISS_HOURS * 3600:
				self.items.pop(k, None)
				return None
			return item
		if not os.path.isfile(os.path.join(self.folder, item["f"])):
			self.items.pop(k, None)
			return None
		item["a"] = now
		return item

	def path(self, item):
		return os.path.join(self.folder, item["f"]) if item and item.get("f") else None

	def peek(self, k):
		"""The item without touching the drive or the last-use time (called on every channel list move)."""
		return self.items.get(k)

	def backdropPath(self, item):
		return os.path.join(self.folder, item["b"]) if item and item.get("b") else None

	def addBackdrop(self, k, name, size=0, now=None):
		"""A backdrop downloaded later for an item that has its poster ("" = TMDB has none)."""
		item = self.items.get(k)
		if not item:
			return None
		item["b"] = name
		item["a"] = now or time.time()
		self.dirty = True
		if self.total is not None:
			self.total += size
		return item

	def put(self, k, item, now=None, size=0):
		item["a"] = now or time.time()
		self.items[k] = item
		self.dirty = True
		if self.total is not None:
			self.total += size

	def save(self):
		tmp = os.path.join(self.folder, INDEX + ".tmp")
		try:
			with open(tmp, "w") as f:
				json.dump(self.items, f)
			os.rename(tmp, os.path.join(self.folder, INDEX))
			self.dirty = False
			return True
		except Exception as e:
			log("cache save: %s" % e)
			return False

	def trim(self, limitMB):
		"""Delete the least recently used posters and backdrops until the folder is under the limit; only our own
		.jpg files (<key>.jpg, <key>b.jpg).
		The folder is scanned only the first time and when the known total passes the limit."""
		limit = limitMB * 1024 * 1024
		if self.total is not None and self.total <= limit:
			return 0
		files = []
		total = 0
		for name in os.listdir(self.folder):
			if not re.match(r"^[0-9a-f]{16}b?\.jpg$", name):
				continue
			p = os.path.join(self.folder, name)
			try:
				size = os.path.getsize(p)
			except OSError:
				continue
			total += size
			files.append(name)
		if total <= limit:
			self.total = total
			return 0
		used = {}
		for item in self.items.values():
			for field in ("f", "b"):
				if item.get(field):
					used[item[field]] = item.get("a", 0)
		files.sort(key=lambda n: used.get(n, 0))
		removed = 0
		for name in files:
			if total <= limit * 0.9:
				break
			p = os.path.join(self.folder, name)
			try:
				total -= os.path.getsize(p)
				os.remove(p)
				removed += 1
			except OSError:
				pass
		for k in [k for k, item in self.items.items() if item.get("f") and not os.path.isfile(os.path.join(self.folder, item["f"]))]:
			item = self.items.pop(k)
			self.dirty = True
			if item.get("b"):  # the poster went first: its backdrop goes with it
				p = os.path.join(self.folder, item["b"])
				try:
					total -= os.path.getsize(p)
					os.remove(p)
				except OSError:
					pass
		for item in self.items.values():
			if item.get("b") and not os.path.isfile(os.path.join(self.folder, item["b"])):
				item.pop("b", None)  # backdrop removed, poster kept: downloaded again when wanted
				self.dirty = True
		self.total = total
		return removed


# ---------------------------------------------------------------- rate limit
class Limiter(object):
	"""At most one request every GAP seconds and DAILY per day; after an error the pause doubles (1, 2, 4... 60 min)."""
	GAP = 2
	DAILY = 1000

	def __init__(self):
		self.last = 0
		self.day = ""
		self.count = 0
		self.pauseUntil = 0
		self.backoff = 0

	def allowed(self, now=None):
		now = now or time.time()
		today = time.strftime("%Y%m%d", time.localtime(now))
		if today != self.day:
			self.day, self.count = today, 0
		return now >= self.pauseUntil and now - self.last >= self.GAP and self.count < self.DAILY

	def used(self, n=1, now=None):
		self.last = now or time.time()
		self.count += n

	def ok(self):
		self.backoff = 0

	def failed(self, now=None):
		self.backoff = min(60, self.backoff * 2 or 1)
		self.pauseUntil = (now or time.time()) + self.backoff * 60


def eventTitle(event):
	"""Use an explicitly labelled original EPG title; otherwise keep the event name."""
	name = event.getEventName() or ""
	try:
		text = event.getExtendedDescription() or ""
		match = re.search(r"(?:^|[\r\n]|(?<=[.!?]))\s*(?:Tytuł oryginalny|Original title|Titre original|Originaltitel)\s*:\s*([^\r\n]+)", text, re.I)
		if not match:
			return name
		title = match.group(1).strip()
		if not title or len(title) > 200:
			return name
		# Only a dedicated country/year line, never dates mentioned in the plot.
		year = re.search(r"(?m)^\s*[A-Z]{2}(?:\s*,\s*[A-Z]{2})*\s*,\s*((?:19|20)\d{2})\s*$", text)
		return title + (" (%s)" % year.group(1) if year and not titleYear(title) else "")
	except Exception:
		return name
