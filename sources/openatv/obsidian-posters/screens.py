# -*- coding: utf-8 -*-
# Obsidian Posters: a poster beside the infobar, fetched on demand. After a zap the app waits a few seconds; if the
# programme is a film, series or documentary it looks in its cache, otherwise asks TMDB (one search + one image) in
# a worker thread. Posters go only to a USB/HDD drive the user chose, never to the flash; nothing runs while enigma2
# starts (timers only) and every entry point is guarded and logged to /tmp/ObsidianPosters.log.
import os
import threading
import time
from os.path import dirname, exists, join

from enigma import eTimer, iPlayableService

from Components.ActionMap import ActionMap
from Components.config import ConfigSelection, ConfigSubsection, ConfigText, ConfigYesNo, config, configfile
from Components.Label import Label
from Components.Pixmap import Pixmap
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen

from . import _
from . import data, slot, storage, tmdb
from .data import log

PLUGIN_DIR = dirname(__file__)
VERSION = "1.1.0"
try:
	with open(join(PLUGIN_DIR, "version.txt")) as f:
		VERSION = f.read().strip() or VERSION
except Exception:
	pass

SHOW_DELAY = 300  # ms the infobar must stay before the card follows it
DELAY = 2000  # ms on the same programme before TMDB is asked (fast zapping costs nothing); the cache is read at once
CACHE_DELAY = 300  # ms after a zap or new EPG before the cache is read (the event info settles)
KEY_FILES = ("/etc/enigma2/tmdb.txt",)  # plus tmdb.txt at the root of every drive

config.plugins.ObsidianPosters = ConfigSubsection()
cfg = config.plugins.ObsidianPosters
cfg.enabled = ConfigYesNo(default=True)  # turned off only by a refused key
cfg.mode = ConfigSelection(default="infobar", choices=[("infobar", _("In the infobar")), ("card", _("Slide-in card")),
	("film", _("Film card")), ("off", _("Off"))])
cfg.key = ConfigText(default="")
cfg.drive = ConfigText(default="")
cfg.cache = ConfigSelection(default="100", choices=[("50", "50 MB"), ("100", "100 MB"), ("200", "200 MB")])
cfg.types = ConfigSelection(default="all", choices=[("all", _("Films, series, documentaries")), ("movie", _("Films only")),
	("movietv", _("Films and series"))])
cfg.slide = ConfigYesNo(default=True)
cfg.time = ConfigSelection(default="8", choices=[("5", "5 s"), ("8", "8 s"), ("10", "10 s"), ("15", "15 s")])
cfg.corner = ConfigSelection(default="right", choices=[("right", _("Top right")), ("left", _("Top left"))])
cfg.backdrops = ConfigYesNo(default=False)  # film stills for the Floating and Slate channel lists (one more download per title)


def obsidianActive():
	"""An Obsidian add-on: with another skin no service runs and no screen opens."""
	try:
		return config.skin.primary_skin.value.startswith("Obsidian-FHD")
	except Exception:
		return False


def notObsidian(session):
	"""True (after a short message) when the Obsidian skin is not the active one."""
	if obsidianActive():
		return False
	session.open(MessageBox, _("This app works only with the Obsidian FHD skin."), MessageBox.TYPE_INFO, timeout=8)
	return True


def saveSettings():
	config.save()
	configfile.save()


def useSlot():
	"""The poster goes inside the infobar: chosen, and the active infobar has a poster slot."""
	return slot.mode() == "infobar" and slot.present()


def autoTime():
	"""ms a poster that arrives after a zap stays on screen (infobar poster mode or floating card)."""
	return int(cfg.time.value) * 1000


def types():
	return {"all": ("movie", "tv", "doc"), "movie": ("movie",), "movietv": ("movie", "tv")}.get(cfg.types.value, ("movie", "tv", "doc"))


def masked(k):
	return (k[:4] + u"•" * 6 + k[-4:]) if len(k) > 12 else u""


def language():
	try:
		from Components.Language import language as lang
		code = lang.getLanguage() or "en_US"  # "fr_FR"
		return code.replace("_", "-")
	except Exception:
		return "en-US"


# ---------------------------------------------------------------- background jobs (one at a time)
class Job(object):
	"""Runs func(*args) in a thread; done(result, error) is called on the main thread."""
	busy = False

	def __init__(self, func, args, done):
		self.func, self.args, self.done = func, args, done
		self.result = self.error = None
		self.finished = False
		self.timer = eTimer()
		try:
			self.timer.callback.append(self.poll)
		except AttributeError:
			self.timer_conn = self.timer.timeout.connect(self.poll)

	def start(self):
		if Job.busy:
			return False
		Job.busy = True
		thread = threading.Thread(target=self.run)
		thread.daemon = True
		thread.start()
		self.timer.start(300, False)
		return True

	def run(self):
		try:
			self.result = self.func(*self.args)
		except Exception as e:
			self.error = e
		self.finished = True

	def poll(self):
		if not self.finished:
			return
		self.timer.stop()
		Job.busy = False
		try:
			self.done(self.result, self.error)
		except Exception as e:
			log("job done: %s" % e)


_connections = []  # eTimer objects take no new attributes: keep the connections (non-OpenATV images) here


def newTimer(callback):
	t = eTimer()
	try:
		t.callback.append(callback)
	except AttributeError:
		_connections.append(t.timeout.connect(callback))
	return t


# ---------------------------------------------------------------- key import from a file
def keyFromFiles():
	paths = list(KEY_FILES) + [join(m, "tmdb.txt") for m in storage.mounts()]
	for p in paths:
		try:
			if exists(p) and os.path.getsize(p) < 4096:
				with open(p) as f:
					for line in f:
						k = line.strip()
						if tmdb.validKey(k):
							return k, p
		except Exception as e:
			log("key file %s: %s" % (p, e))
	return None, None


def clockBottom(side):
	"""Bottom edge of the Obsidian Permanent clock when it is on and on this side, else None."""
	try:
		c = config.plugins.obsidianclock
		if not c.enabled.value or c.position.value != side:
			return None
		scale = {"small": .8, "medium": 1., "large": 1.2}[c.size.value]
		h = {"minimal": 60, "flip": 100, "stacked": 176 if c.seconds.value else 140}[c.design.value]
		return 52 + int(h * scale)
	except Exception:
		return None


# ---------------------------------------------------------------- the film card (own screen, works on every skin)
class FilmCard(Screen):
	"""Full width over the picture: a black gradient from the bottom (film_gradient.png), poster and
	details. Never modal: every key keeps working, the infobar or a zap closes it."""
	X = 360

	def __init__(self, session):
		self.skin = """<screen name="ObsidianPostersFilm" position="0,400" size="1920,680" backgroundColor="#ff000000" flags="wfNoBorder" zPosition="5">
			<ePixmap pixmap="%s" position="0,0" size="1920,680" alphatest="blend" zPosition="-1" />
			<widget name="poster" position="80,275" size="240,360" scale="1" zPosition="1" />
			<widget name="channel" position="%d,262" size="1400,30" font="Regular;22" foregroundColor="#0000f0ff" backgroundColor="#00040609" transparent="1" noWrap="1" />
			<widget name="title" position="%d,290" size="1480,76" font="SemiBold;58" foregroundColor="#00f5f7fa" backgroundColor="#00040609" transparent="1" noWrap="1" />
			<ePixmap pixmap="%s" position="%d,386" size="123,16" alphatest="blend" zPosition="1" />
			<widget name="stars" position="%d,376" size="140,36" font="Regular;26" foregroundColor="#00ffb800" backgroundColor="#00040609" transparent="1" noWrap="1" />
			<widget name="meta" position="%d,377" size="1100,36" font="Regular;25" foregroundColor="#00a5afba" backgroundColor="#00040609" transparent="1" noWrap="1" />
			<widget name="time" position="%d,420" size="190,32" font="Regular;23" foregroundColor="#00a5afba" backgroundColor="#00040609" transparent="1" noWrap="1" />
			<eLabel position="%d,434" size="420,6" backgroundColor="#003c444e" zPosition="1" />
			<widget name="progress" position="%d,434" size="420,6" backgroundColor="#0000f0ff" zPosition="2" />
			<widget name="left" position="%d,420" size="160,32" font="Regular;23" foregroundColor="#00a5afba" backgroundColor="#00040609" transparent="1" noWrap="1" />
			<widget name="plot" position="%d,466" size="1440,190" font="Regular;28" foregroundColor="#00d7dee6" backgroundColor="#00040609" transparent="1" />
		</screen>""" % (join(PLUGIN_DIR, "film_gradient.png"), self.X, self.X - 3, join(PLUGIN_DIR, "tmdb.png"), self.X, self.X + 134, self.X + 282,
			self.X, self.X + 190, self.X + 190, self.X + 625, self.X)
		Screen.__init__(self, session)
		self["poster"] = Pixmap()
		for name in ("channel", "title", "stars", "meta", "time", "left", "plot", "progress"):
			self[name] = Label("")

	def setItem(self, path, item, channel, begin, duration):
		"""False when the image cannot be read (the card then stays closed)."""
		try:
			from enigma import eSize
			from Tools.LoadPixmap import LoadPixmap
			pix = LoadPixmap(path)
			if pix is None or self["poster"].instance is None:
				return False
			self["poster"].instance.setPixmap(pix)
			kind = _("Series") if item.get("k") == "tv" else _("Film")
			stars, meta = slot.describe(item, kind, _)
			self["channel"].setText((channel or "").upper())
			self["title"].setText(item.get("n") or "")
			self["stars"].setText(stars)
			self["meta"].setText(meta)
			plot = item.get("p") or item.get("o") or ""
			self["plot"].setText(plot)
			bar = self["progress"].instance
			size = bar.size()
			now = time.time()
			if begin and duration:
				start, end = time.strftime("%H:%M", time.localtime(begin)), time.strftime("%H:%M", time.localtime(begin + duration))
				self["time"].setText("%s - %s" % (start, end))
				self["left"].setText("+%d min" % max(0, (begin + duration - now) // 60))
				done = max(0.0, min(1.0, (now - begin) / float(duration)))
				bar.resize(eSize(max(1, int(size.width() * done)), size.height()))
			else:
				self["time"].setText("")
				self["left"].setText("")
				bar.resize(eSize(1, size.height()))
			return True
		except Exception as e:
			log("film card: %s" % e)
			return False


# ---------------------------------------------------------------- whole on-screen layer alpha, for the fade
ALPHA_FILE = "/proc/stb/video/alpha"
FADE_STEPS = (64, 128, 192)  # each step is a driver write the GUI waits for: 3 steps every FADE_MS (was 7 every 40 ms)
FADE_MS = 60


def alphaTarget():
	"""The user's OSD transparency setting: what the layer must always return to."""
	try:
		return int(config.av.osd_alpha.value)
	except Exception:
		return 255


def setAlpha(value):
	try:
		with open(ALPHA_FILE, "w") as f:
			f.write("%d" % value)
		return True
	except Exception:
		return False


# ---------------------------------------------------------------- the poster window
class PosterPanel(Screen):
	W, H = 256, 384  # with the margins as wide as the clock card of Glass and Halo (280)

	def __init__(self, session):
		x = 1920 - 40 - self.W - 24 if cfg.corner.value == "right" else 40
		y = max(clockBottom(cfg.corner.value) or 0, 156)  # under the infobar clock (top right) and the permanent clock
		self.x, self.y = x, y + 16
		self.step = 0
		self.leaving = False
		self.skin = """<screen name="ObsidianPostersPanel" position="%d,%d" size="%d,%d" backgroundColor="#ff000000" flags="wfNoBorder" zPosition="5">
			<eLabel position="0,0" size="%d,%d" backgroundColor="#000d1117" cornerRadius="14" zPosition="-1" />
			<widget name="poster" position="12,12" size="%d,%d" scale="1" zPosition="1" />
			<widget name="title" position="12,%d" size="%d,38" font="SemiBold;26" foregroundColor="#00ffffff" backgroundColor="#000d1117" transparent="1" noWrap="1" valign="center" />
			<widget name="stars" position="12,%d" size="136,34" font="Regular;26" foregroundColor="#00ffb800" backgroundColor="#000d1117" transparent="1" noWrap="1" valign="center" />
			<widget name="rating" position="152,%d" size="%d,34" font="SemiBold;24" foregroundColor="#00ffffff" backgroundColor="#000d1117" transparent="1" noWrap="1" valign="center" halign="right" />
			<widget name="meta" position="12,%d" size="%d,32" font="Regular;23" foregroundColor="#00d7dee6" backgroundColor="#000d1117" transparent="1" noWrap="1" valign="center" />
		</screen>""" % (x, y + 16, self.W + 24, self.H + 128, self.W + 24, self.H + 128, self.W, self.H,
			self.H + 18, self.W, self.H + 56, self.H + 56, self.W - 140, self.H + 90, self.W)
		Screen.__init__(self, session)
		self["poster"] = Pixmap()
		self["title"] = Label("")
		self["stars"] = Label("")
		self["rating"] = Label("")
		self["meta"] = Label("")
		self.slideTimer = newTimer(self.slideStep)

	SLIDE = (1.0, .62, .36, .2, .1, .045, .015, 0)  # share of the way still to go: eased, 8 moves ~0.3 s

	def slideIn(self):
		"""Show the card sliding in from its screen edge (the Solo2 has no window fade)."""
		if not cfg.slide.value:
			try:
				from enigma import ePoint
				self.instance.move(ePoint(self.x, self.y))
			except Exception:
				pass
			self.show()
			return
		self.step = 0
		self.leaving = False
		self.slideStep()
		self.show()
		self.slideTimer.start(40, False)

	def slideOut(self):
		"""Slide back to the screen edge, then hide."""
		if not self.shown:
			return
		if not cfg.slide.value:
			self.hide()
			return
		self.step = 0
		self.leaving = True
		self.slideTimer.start(40, False)

	def slideStep(self):
		try:
			from enigma import ePoint
			left = self.SLIDE[len(self.SLIDE) - 1 - self.step if self.leaving else self.step]
			off = int((self.W + 24 + 40) * left)
			self.instance.move(ePoint(self.x + off if cfg.corner.value == "right" else self.x - off, self.y))
		except Exception as e:
			log("slide: %s" % e)
			left = 0
		self.step += 1
		if self.leaving:
			if self.step >= len(self.SLIDE):
				self.hide()
		elif left == 0 or self.step >= len(self.SLIDE):
			self.slideTimer.stop()

	def hide(self):
		self.slideTimer.stop()
		Screen.hide(self)

	def setItem(self, path, item):
		"""False when the image cannot be read (the panel then stays hidden)."""
		try:
			from Tools.LoadPixmap import LoadPixmap
			pix = LoadPixmap(path)
			if pix is None or self["poster"].instance is None:
				return False
			self["poster"].instance.setPixmap(pix)
		except Exception as e:
			log("pixmap: %s" % e)
			return False
		self["title"].setText(item.get("n") or "")
		self["stars"].setText(slot.stars(item.get("r")) if item.get("r") else "")
		self["rating"].setText(u"%.1f" % item["r"] if item.get("r") else "")
		meta = [str(item["y"])] if item.get("y") else []
		meta.append(_("Series") if item.get("k") == "tv" else _("Film"))
		self["meta"].setText(u"  \u00b7  ".join(meta))
		return True


# ---------------------------------------------------------------- the service: zap -> delay -> cache or TMDB
class Service(object):
	instance = None

	@classmethod
	def start(cls, session):
		if cls.instance is None:
			cls.instance = Service(session)

	def __init__(self, session):
		self.session = session
		self.panel = None
		self.infobar = None
		self.cache = None
		self.cacheFolder = None
		self.limiter = data.Limiter()
		self.item = None  # (path, item) of the current programme, or None
		self.title = ""
		self.channel = ""
		self.attachTimer = newTimer(self.attach)
		self.delayTimer = newTimer(self.lookup)
		self.cacheTimer = newTimer(lambda: self.lookup(online=False))
		self.autoTimer = newTimer(self.autoDone)
		self.showTimer = newTimer(self.showWithInfobar)
		self.film = None
		self.filmState = ""  # "", "in", "shown", "out"
		self.filmPending = False
		self.filmStep = 0
		self.filmOpenTimer = newTimer(self.openFilm)
		self.filmFadeTimer = newTimer(self.filmFade)
		self.filmEndTimer = newTimer(self.filmEnd)
		self.filmGuardTimer = newTimer(self.filmGuard)
		self.saveTimer = newTimer(self.saveCache)  # the index is written at most every 30 s, not after each poster
		from .events import EventCards
		self.eventCards = EventCards(self)
		self.attachTimer.start(5000, False)

	@classmethod
	def stop(cls):
		if cls.instance is not None:
			cls.instance.eventCards.close()
			cls.instance.saveCache()

	def saveCache(self):
		if self.cache is not None and self.cache.dirty and not self.cache.save():
			storage.forget()  # the drive may be gone: check it again before the next use

	# -------- hooks
	def attach(self):
		try:
			from Screens.InfoBar import InfoBar
			ib = InfoBar.instance
			if ib is None:
				return
			self.attachTimer.stop()
			self.infobar = ib
			self.panel = self.session.instantiateDialog(PosterPanel)
			ib.onShow.append(self.infobarShown)
			ib.onHide.append(self.infobarHidden)
			self.session.nav.event.append(self.navEvent)
			setAlpha(alphaTarget())  # never start from a fade left unfinished
			if not cfg.key.value:
				k, path = keyFromFiles()
				if k:
					cfg.key.value = k
					cfg.key.save()
					saveSettings()
					log("key imported from %s" % path)
			self.delayTimer.start(DELAY, True)
		except Exception as e:
			self.attachTimer.stop()
			log("attach: %s" % e)

	def navEvent(self, event):
		try:
			if event in (iPlayableService.evStart, iPlayableService.evUpdatedEventInfo):
				self.eventCards.invalidate()
			if event == iPlayableService.evStart:  # a zap: the old poster goes at once
				self.item = None
				self.title = ""
				self.hidePanel()
				slot.clear()
				self.closeFilm()
				self.cacheTimer.start(CACHE_DELAY, True)
				self.delayTimer.start(DELAY, True)
			elif event == iPlayableService.evUpdatedEventInfo:  # EPG refresh or next programme: checked by title
				self.cacheTimer.start(CACHE_DELAY, True)
				self.delayTimer.start(DELAY, True)
		except Exception as e:
			log("nav event: %s" % e)

	def infobarShown(self):
		self.filmOpenTimer.stop()
		self.closeFilm()
		# wait a moment: an infobar opened and closed at once (second OK, EXIT, zap) would only flash the dark card
		self.showTimer.start(SHOW_DELAY, True)

	def showWithInfobar(self):
		if self.infobar and self.infobar.shown:
			self.showPanel()

	def infobarHidden(self):
		self.showTimer.stop()
		if self.eventCards.visible():
			return
		if self.item and slot.mode() == "film":  # after every infobar, also one opened with OK
			self.filmOpenTimer.start(250, True)
		if not self.autoTimer.isActive():  # a poster that just arrived stays its few seconds
			self.hidePanel(slide=True)

	def onLiveTV(self):
		"""True when only live TV (with or without the infobar) is on screen: no menu, EPG or standby."""
		try:
			from Screens.Standby import inStandby
			return not inStandby and self.session.current_dialog is self.infobar
		except Exception:
			return False

	def showPanel(self, auto=False):
		"""With the infobar; auto: the poster has just arrived after a zap, shown for autoTime() even without it."""
		try:
			if self.eventCards.visible():
				return
			if not (self.panel and self.item and cfg.enabled.value and self.infobar) or useSlot() or slot.mode() not in ("infobar", "card"):
				return  # the infobar's poster slot, the film card or Off
			if auto:
				if not self.onLiveTV():
					return
				if not self.infobar.shown:
					self.autoTimer.start(autoTime(), True)
			elif not self.infobar.shown:
				return
			if self.panel.setItem(*self.item):
				self.panel.slideIn()
		except Exception as e:
			log("show: %s" % e)

	def autoDone(self):
		if not (self.infobar and self.infobar.shown):
			self.hidePanel(slide=True)

	def hidePanel(self, slide=False):
		try:
			self.autoTimer.stop()
			if self.panel:
				if slide:
					self.panel.slideOut()
				else:
					self.panel.hide()
		except Exception:
			pass

	# -------- lookup
	def currentEvent(self):
		service = self.session.nav.getCurrentService()
		info = service and service.info()
		event = info and info.getEvent(0)
		if not event:
			return "", None, ""
		try:
			channel = info.getName() or ""
		except Exception:
			channel = ""
		genre = None
		try:
			genres = event.getGenreDataList()  # OpenATV: [(level1, level2)]
			if genres:
				genre = genres[0][0]
		except Exception:
			try:
				g = event.getGenreData()  # OpenPLi
				genre = g and g.getLevel1()
			except Exception:
				pass
		return data.eventTitle(event), genre, channel

	def folder(self):
		path = storage.folder(cfg.drive.value) if cfg.drive.value else None
		if path != self.cacheFolder:
			if self.cache is not None and self.cache.dirty:
				self.cache.save()  # unsaved index of the previous folder (drive changed or gone)
			self.cacheFolder = path
			self.cache = data.Cache(path) if path else None
		return self.cache

	def present(self):
		"""The poster of the current programme has arrived: into the infobar's poster slot when the infobar has one
		(kept open autoTime(), opened again if it already closed), otherwise the floating card."""
		if self.eventCards.visible():
			if useSlot() and self.item:
				path, item = self.item
				slot.fill(path, self.withPlot(item), _("Series") if item.get("k") == "tv" else _("Film"), plot=not self.encrypted(), tr=_, channel=self.channel)
			return
		if slot.mode() == "film":
			self.filmPending = True
			if not self.infobar.shown:
				self.filmOpenTimer.start(250, True)
			return
		if not useSlot():
			self.showPanel(auto=True)
			return
		try:
			path, item = self.item
			slot.fill(path, self.withPlot(item), _("Series") if item.get("k") == "tv" else _("Film"), plot=not self.encrypted(), tr=_, channel=self.channel)
			if not self.onLiveTV():
				return
			ib = self.infobar
			if not ib.shown:
				ib.doShow()
			ib.hideTimer.start(autoTime(), True)
		except Exception as e:
			log("slot: %s" % e)

	# -------- film card: opens when the infobar has gone, fades the whole on-screen layer in and out
	def eventTimes(self):
		try:
			event = self.session.nav.getCurrentService().info().getEvent(0)
			return event.getBeginTime(), event.getDuration()
		except Exception:
			return 0, 0

	def withPlot(self, item):
		"""TMDB has no plot in this language: the channel's own EPG text, for display only (never saved in the cache)."""
		if item.get("p") or item.get("o"):
			return item
		try:
			event = self.session.nav.getCurrentService().info().getEvent(0)
			text = (event.getExtendedDescription() or event.getShortDescription() or "").strip()
		except Exception:
			text = ""
		if not text or text == item.get("n"):
			return item
		item = dict(item)
		item["o"] = tmdb.shortPlot(text)
		item["p"] = tmdb.shortPlot(text, 520)
		return item

	def secondInfobarShown(self):
		"""OK twice closes the infobar first and then opens the second infobar, which the film card must never cover."""
		for name in ("secondInfoBarScreen", "secondInfoBarScreenSimple"):  # the second name is OpenPLi only
			screen = getattr(self.infobar, name, None)
			if screen and getattr(screen, "shown", False):
				return True
		return False

	def openFilm(self):
		try:
			self.filmPending = False
			if not (self.item and slot.mode() == "film" and cfg.enabled.value and self.infobar) or self.infobar.shown or not self.onLiveTV() or self.secondInfobarShown():
				return
			self.film = self.session.instantiateDialog(FilmCard)  # exists only while open: the gradient takes ~5 MB
			if not self.film.setItem(self.item[0], self.withPlot(self.item[1]), self.channel, *self.eventTimes()):
				self.closeFilm()
				return
			self.filmStep = 0
			self.filmState = "in"
			faded = exists(ALPHA_FILE) and setAlpha(0)
			self.film.show()
			if faded:
				self.filmFadeTimer.start(FADE_MS, False)
			else:
				self.filmState = "shown"
			self.filmEndTimer.start(autoTime(), True)
			self.filmGuardTimer.start(500, False)
		except Exception as e:
			log("open film: %s" % e)
			self.closeFilm()

	def filmFade(self):
		try:
			if self.filmState == "in":
				if self.filmStep < len(FADE_STEPS):
					setAlpha(min(FADE_STEPS[self.filmStep], alphaTarget()))
					self.filmStep += 1
				else:
					self.filmFadeTimer.stop()
					setAlpha(alphaTarget())
					self.filmState = "shown"
			elif self.filmState == "out":
				if self.filmStep > 0:
					self.filmStep -= 1
					setAlpha(min(FADE_STEPS[self.filmStep], alphaTarget()))
				else:
					self.closeFilm()
			else:
				self.filmFadeTimer.stop()
		except Exception as e:
			log("film fade: %s" % e)
			self.closeFilm()

	def filmEnd(self):
		if self.filmState in ("in", "shown") and exists(ALPHA_FILE):
			self.filmStep = len(FADE_STEPS)
			self.filmState = "out"
			self.filmFadeTimer.start(FADE_MS, False)
		else:
			self.closeFilm()

	def filmGuard(self):
		# a menu, the EPG, standby or the second infobar came up: the card goes at once
		if self.filmState and (not self.onLiveTV() or self.secondInfobarShown()):
			self.closeFilm()

	def closeFilm(self):
		"""Closes at once and always gives the on-screen layer its normal alpha back."""
		self.filmPending = False
		for timer in (self.filmOpenTimer, self.filmFadeTimer, self.filmEndTimer, self.filmGuardTimer):
			timer.stop()
		film, self.film = self.film, None
		try:
			if film:
				film.hide()
				self.session.deleteDialog(film)
		except Exception as e:
			log("close film: %s" % e)
		if self.filmState:
			self.filmState = ""
			setAlpha(alphaTarget())

	def modeChanged(self):
		self.hidePanel()
		slot.clear()
		self.closeFilm()
		self.item = None
		self.title = ""
		self.cacheTimer.start(CACHE_DELAY, True)

	def encrypted(self):
		"""True on encrypted channels: their infobar shows the CA information where the plot line would go."""
		try:
			from enigma import iServiceInformation
			info = self.session.nav.getCurrentService().info()
			return info.getInfo(iServiceInformation.sIsCrypted) == 1
		except Exception:
			return False

	def eventInfo(self, event):
		"""(title, genre) of an EPG event, as currentEvent() reads them."""
		genre = None
		try:
			genres = event.getGenreDataList()  # OpenATV: [(level1, level2)]
			if genres:
				genre = genres[0][0]
		except Exception:
			try:
				g = event.getGenreData()  # OpenPLi
				genre = g and g.getLevel1()
			except Exception:
				pass
		return data.eventTitle(event), genre

	def peek(self, event=None):
		"""The playing programme has a saved poster that lookup() will show: the same checks, cache only. 'event': the
		infobar's own EPG event (right after a zap the service's event info can still be empty)."""
		try:
			if not cfg.enabled.value or slot.mode() == "off":
				return False
			title, genre, channel = self.currentEvent()
			if event is not None:
				title, genre = self.eventInfo(event)
				if not channel:
					try:
						channel = self.session.nav.getCurrentService().info().getName() or ""
					except Exception:
						channel = ""
			if not title or not data.worthSearch(title, genre, types(), channel):
				return False
			cache = self.folder()
			item = cache.get(data.key(title)) if cache is not None else None
			return bool(item and item.get("f") and "o" in item and "g" in item and "p" in item)
		except Exception:
			return False

	def lookup(self, online=True):
		try:
			if not cfg.enabled.value or slot.mode() == "off":
				return
			title, genre, channel = self.currentEvent()
			self.channel = channel
			if title == self.title and self.item:
				return  # same programme, poster already there
			if title != self.title:
				self.item = None
				self.hidePanel()
				slot.clear()
				self.closeFilm()
			self.title = title
			if not data.worthSearch(title, genre, types(), channel):
				return
			cache = self.folder()
			if cache is None:
				return
			k = data.key(title)
			item = cache.get(k)
			if item is not None and item.get("f") and ("o" not in item or "g" not in item or "p" not in item):
				item = None  # saved by an older version without the plot or genres: fetched once more
			if item is not None:
				if item.get("f"):
					self.item = (cache.path(item), item)
					self.present()
				return
			if not online:
				return
			if not cfg.key.value or Job.busy or not self.limiter.allowed():
				return
			self.limiter.used(4 if cfg.backdrops.value else 3)  # includes a possible localized-title retry
			Job(fetch, (cfg.key.value, title, language(), cache.folder, cfg.backdrops.value),
				lambda result, error: self.fetched(title, k, result, error)).start()
		except Exception as e:
			log("lookup: %s" % e)

	def fetched(self, title, k, result, error):
		cache = self.folder()
		if error is not None:
			kind = getattr(error, "kind", "")
			log("fetch %r: %s" % (title, error))
			if not kind:
				storage.forget()  # a write error (drive full or gone): full drive check before the next use
			if kind == "key":
				cfg.enabled.value = False  # a refused key: stop asking until the user enters a new one
				cfg.enabled.save()
				saveSettings()
			elif kind in ("limit", "server", "network"):
				self.limiter.failed()
			return
		self.limiter.ok()
		if cache is None:
			return
		item = result or {"t": title, "f": ""}
		size = 0
		for p in (cache.path(item), cache.backdropPath(item)):
			try:
				size += os.path.getsize(p) if p else 0
			except OSError:
				pass
		cache.put(k, item, size=size)
		cache.trim(int(cfg.cache.value))  # no folder scan while the known total is under the limit
		if not self.saveTimer.isActive():
			self.saveTimer.start(30000, True)
		if item.get("f") and title == self.title:
			self.item = (cache.path(item), item)
			self.present()


def writeImage(folder, name, image):
	tmp = join(folder, name + ".part")
	with open(tmp, "wb") as f:
		f.write(image)
	os.rename(tmp, join(folder, name))


def fetch(key, title, lang, folder, backdrop=False):
	"""Worker thread: search TMDB, write the poster (and the backdrop when asked) into the own folder; returns the
	cache item or None. A failed backdrop never costs the poster."""
	info, image = tmdb.search(key, data.cleanTitle(title), data.titleYear(title), lang)
	if not info:
		return None
	name = data.key(title) + ".jpg"
	if not storage.offFlash(folder):  # the drive went away meanwhile
		return None
	writeImage(folder, name, image)
	info.update({"t": title, "f": name})
	if backdrop:
		info["b"] = fetchBackdrop(key, info.get("bp"), data.key(title), folder)
	return info


def fetchBackdrop(key, bp, k, folder):
	"""Worker thread: the backdrop file name ("<key>b.jpg"), or "" when TMDB has none. Network errors are raised."""
	try:
		image = tmdb.backdrop(key, bp)
	except tmdb.ApiError as e:
		if e.kind == "key" or e.kind == "limit":
			raise
		log("backdrop: %s" % e)
		return ""
	if not image or not storage.offFlash(folder):
		return ""
	name = k + "b.jpg"
	writeImage(folder, name, image)
	return name


# ---------------------------------------------------------------- settings for the Obsidian Apps page
def cacheText():
	path = storage.folder(cfg.drive.value, create=False) if cfg.drive.value else None
	if not path:
		return _("None")
	count = backs = size = 0
	for name in os.listdir(path):
		if name.endswith(".jpg"):
			if name.endswith("b.jpg"):
				backs += 1
			else:
				count += 1
			size += os.path.getsize(join(path, name))
	if backs:
		return _("%d posters, %d backdrops, %.1f MB") % (count, backs, size / 1048576.0)
	return _("%d posters, %.1f MB") % (count, size / 1048576.0)


def driveText():
	if not cfg.drive.value:
		return _("Not chosen")
	# the cached check (at most once a minute per drive): the full one writes a test file on the drive every time
	why = storage.usableCached(cfg.drive.value, storage.STOP_FREE_MB)
	return cfg.drive.value + ("" if not why else "  (" + _(why) + ")")


CHOICES = (("mode", cfg.mode), ("time", cfg.time), ("slide", cfg.slide), ("types", cfg.types), ("cache", cfg.cache), ("corner", cfg.corner),
	("backdrops", cfg.backdrops))


def modeRow():
	if slot.locked():  # the Cinema infobar: In the infobar or Off only
		on = cfg.mode.value != "off"
		return {"key": "mode", "label": _("Poster display"), "kind": "choice",
			"value": _("In the infobar") if on else _("Off"),
			"help": _("Set by the Cinema infobar: the poster fills its poster place. Choose another infobar style for the other modes.")}
	return {"key": "mode", "label": _("Poster display"), "kind": "choice", "value": cfg.mode.getText(),
		"help": _("In the infobar where the style supports it, otherwise the slide-in card. Film card: full details after the infobar closes.")}


def settingRows():
	"""[{key, label, value, kind ("action" or "choice"), help}] in display order."""
	return [
		modeRow(),
		{"key": "key", "label": _("TMDB key"), "kind": "action", "value": masked(cfg.key.value) or _("Not set"),
			"help": _("OK: enter your free TMDB key with the phone (QR code), a tmdb.txt file or the remote.")},
		{"key": "drive", "label": _("Poster folder"), "kind": "action", "value": driveText(),
			"help": _("OK: choose the USB or HDD drive. Posters never go to the receiver's flash.")},
		{"key": "types", "label": _("Posters for"), "kind": "choice", "value": cfg.types.getText(),
			"help": _("News, sport and shows never get a poster.")},
		{"key": "cache", "label": _("Cache size"), "kind": "choice", "value": cfg.cache.getText(),
			"help": _("The oldest posters are deleted above this size.")},
		{"key": "time", "label": _("Poster time"), "kind": "choice", "value": cfg.time.getText(),
			"help": _("How long a poster stays after a zap; in the Glass infobar it keeps the infobar open as long.")},
		{"key": "slide", "label": _("Slide in"), "kind": "choice", "value": _("On") if cfg.slide.value else _("Off"),
			"help": _("The poster slides in from the screen edge; Off shows it at once.")},
		{"key": "corner", "label": _("Position"), "kind": "choice", "value": cfg.corner.getText(),
			"help": _("Where the poster appears. Applies after a GUI restart.")},
		{"key": "backdrops", "label": _("Backdrops"), "kind": "choice", "value": _("On") if cfg.backdrops.value else _("Off"),
			"help": _("Floating and Slate channel lists: a still of the selected programme (Slate: as the list background). One more download per title (about 100 KB).")},
		{"key": "clear", "label": _("Cache"), "kind": "action", "value": cacheText(),
			"help": _("OK: delete all saved posters.")},
	]


def changeSetting(key, step):
	for name, item in CHOICES:
		if name == key:
			if name == "mode" and slot.locked():
				# locked by the Cinema infobar: left / right switch between In the infobar and Off only
				item.value = "infobar" if item.value == "off" else "off"
			else:
				item.handleKey(1 if step > 0 else 0)  # KEY_RIGHT / KEY_LEFT
			item.save()
			saveSettings()
			if name == "mode" and Service.instance:
				Service.instance.modeChanged()
			if name in ("mode", "backdrops"):
				from . import backdrops
				backdrops.notify()
			return True
	return False


def statusText():
	return "v%s" % VERSION


class SettingAction(object):
	"""Runs the OK action of an "action" row and calls done() when finished."""

	def __init__(self, session, key, done):
		self.session, self.done = session, done
		try:
			self.run(session, key, done)
		except Exception as e:  # never take the GUI down from a settings row
			log("setting %s: %s" % (key, e))
			done()

	def run(self, session, key, done):
		if key == "key":
			session.openWithCallback(lambda *a: done(), KeyScreen)
		elif key == "drive":
			found = storage.drives()
			if not found:
				text = _("No USB or HDD drive with %d MB free was found. Connect one and try again.") % storage.MIN_FREE_MB
				# drives that are connected but refused, with the reason (read-only, full...)
				text += "".join(u"\n%s: %s" % (m, _(why)) for m, why in storage.refused()[:4])
				session.openWithCallback(lambda *a: done(), MessageBox, text, MessageBox.TYPE_INFO)
				return
			from Screens.ChoiceBox import ChoiceBox
			items = [(u"%s  (%s)" % (m, _("%d MB free") % free), m) for m, free in found]
			session.openWithCallback(self.gotDrive, ChoiceBox, title=_("Poster folder"), list=items)
		elif key == "clear":
			session.openWithCallback(self.clear, MessageBox, _("Delete all saved posters?"), MessageBox.TYPE_YESNO)
		else:
			done()

	def gotDrive(self, choice):
		if choice:
			cfg.drive.value = choice[1]
			cfg.drive.save()
			saveSettings()
		self.done()

	def clear(self, answer):
		if answer:
			path = storage.folder(cfg.drive.value, create=False) if cfg.drive.value else None
			if path:
				for name in os.listdir(path):
					if name.endswith(".jpg") or name in (data.INDEX, data.INDEX + ".tmp"):
						try:
							os.remove(join(path, name))
						except OSError:
							pass
			if Service.instance:
				Service.instance.cacheFolder = None
				Service.instance.item = None
		self.done()


# ---------------------------------------------------------------- key screen (phone QR, file, remote keyboard)
class KeyScreen(Screen):
	skin = """<screen name="ObsidianPostersKey" position="center,center" size="1200,640" backgroundColor="#0d1117" flags="wfNoBorder">
		<eLabel position="0,0" size="1200,640" backgroundColor="#0d1117" cornerRadius="24" zPosition="-1" />
		<eLabel text="TMDB key" position="50,40" size="700,50" font="Regular;38" foregroundColor="#e6edf3" backgroundColor="#0d1117" />
		<widget name="qr" position="50,120" size="360,360" scale="1" />
		<widget name="url" position="50,495" size="360,36" font="Regular;24" halign="center" foregroundColor="#58a6ff" backgroundColor="#0d1117" />
		<widget name="text" position="460,120" size="690,300" font="Regular;27" foregroundColor="#c9d1d9" backgroundColor="#0d1117" />
		<widget name="status" position="460,430" size="690,100" font="Regular;28" foregroundColor="#3fb950" backgroundColor="#0d1117" />
		<eLabel position="50,568" size="16,16" backgroundColor="#2ea043" cornerRadius="8" />
		<widget name="kgreen" position="76,558" size="300,36" font="Regular;24" foregroundColor="#9aa7b4" backgroundColor="#0d1117" />
		<eLabel position="400,568" size="16,16" backgroundColor="#d29922" cornerRadius="8" />
		<widget name="kyellow" position="426,558" size="300,36" font="Regular;24" foregroundColor="#9aa7b4" backgroundColor="#0d1117" />
		<eLabel position="750,568" size="16,16" backgroundColor="#da3633" cornerRadius="8" />
		<widget name="kred" position="776,558" size="300,36" font="Regular;24" foregroundColor="#9aa7b4" backgroundColor="#0d1117" />
	</screen>"""

	def __init__(self, session):
		Screen.__init__(self, session)
		self["qr"] = Pixmap()
		self["url"] = Label("")
		self["text"] = Label(_("1. Make a free account on themoviedb.org\n2. Settings > API: copy the API Key\n"
			"3. Scan the QR code with the phone (same network) and paste the key\n\nOr put the key in tmdb.txt on the USB stick, or type it with the remote."))
		self["kgreen"] = Label(_("Remote keyboard"))
		self["kyellow"] = Label(_("Read tmdb.txt"))
		self["kred"] = Label(_("Remove key"))
		self["status"] = Label(_("Current key: %s") % masked(cfg.key.value) if cfg.key.value else _("No key yet"))
		self["actions"] = ActionMap(["OkCancelActions", "ColorActions"], {
			"cancel": self.close, "ok": self.close,
			"green": self.keyboard, "yellow": self.fromFile, "red": self.removeKey}, -1)
		self.server = None
		self.qrPath = "/tmp/obsidian-posters-qr.png"
		self.poll = newTimer(self.check)
		self.onLayoutFinish.append(self.startServer)
		self.onClose.append(self.cleanup)

	def startServer(self):
		try:
			from .keyserver import KeyServer
			from . import qr
			self.server = KeyServer()
			url = self.server.start()
			if not url:
				self["url"].setText(_("No network"))
				return
			qr.png(url, self.qrPath, scale=8)
			from Tools.LoadPixmap import LoadPixmap
			pix = LoadPixmap(self.qrPath)
			if pix and self["qr"].instance:
				self["qr"].instance.setPixmap(pix)
			self["url"].setText(url.replace("http://", "").rstrip("/"))
			self.poll.start(500, False)
		except Exception as e:
			log("key screen: %s" % e)
			self["url"].setText(_("Phone entry unavailable"))

	def check(self):
		if self.server and self.server.received:
			k, self.server.received = self.server.received, None
			self.test(k)

	def test(self, k):
		if not k or not tmdb.validKey(k.strip()):
			self["status"].setText(_("This is not a TMDB key."))
			return
		k = k.strip()
		self["status"].setText(_("Checking the key..."))
		if not Job(tmdb.testKey, (k,), lambda ok, error: self.tested(k, ok, error)).start():
			self["status"].setText(_("Busy, try again in a moment."))

	def tested(self, k, ok, error):
		if error is not None:
			self["status"].setText(_("TMDB could not be reached. Check the internet connection."))
			return
		if not ok:
			self["status"].setText(_("TMDB refused this key."))
			return
		cfg.key.value = k
		cfg.key.save()
		cfg.enabled.value = True
		cfg.enabled.save()
		saveSettings()
		self["status"].setText(_("Key saved: %s") % masked(k))

	def keyboard(self):
		from Screens.VirtualKeyBoard import VirtualKeyBoard
		self.session.openWithCallback(lambda text: text and self.test(text), VirtualKeyBoard, title=_("TMDB API Key"), text="")

	def fromFile(self):
		k, path = keyFromFiles()
		if k:
			self.test(k)
		else:
			self["status"].setText(_("No tmdb.txt with a key found (USB root or /etc/enigma2)."))

	def removeKey(self):
		cfg.key.value = ""
		cfg.key.save()
		saveSettings()
		self["status"].setText(_("No key yet"))

	def cleanup(self):
		self.poll.stop()
		if self.server:
			self.server.stop()
		try:
			os.remove(self.qrPath)
		except OSError:
			pass


def previewKey():
	"""Obsidian Apps shows the preview of this mode on the app page (the mode in use)."""
	return slot.mode()


def openScreen(session, display=False):
	if notObsidian(session):
		return
	"""Obsidian Apps > Posters > Open: the key screen when no key is set, otherwise a short status."""
	try:
		if not cfg.key.value:
			session.open(KeyScreen)
			return
		lines = [_("TMDB key: %s") % masked(cfg.key.value), _("Poster folder: %s") % driveText(), _("Cache: %s") % cacheText()]
		if Service.instance and Service.instance.limiter.count:
			lines.append(_("Requests today: %d") % Service.instance.limiter.count)
		session.open(MessageBox, u"\n".join(lines), MessageBox.TYPE_INFO)
	except Exception as e:
		log("open: %s" % e)
