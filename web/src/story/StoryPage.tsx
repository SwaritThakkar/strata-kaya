import { useGSAP } from '@gsap/react'
import { gsap } from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { SplitText } from 'gsap/SplitText'
import Lenis from 'lenis'
import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { prefersReducedMotion } from '../design/tokens'
import type { Bundle, Capture, EvalReport } from './data'
import { loadBundle, siteTime } from './data'
import { BoxedPhoto, Waveform } from './parts'
import { envelopeTokens, renderTokens } from './envelope'
import { FallbackStack } from './FallbackStack'
import { HeroSheet } from './film/HeroSheet'
import { heroQuad, quadMatrix } from './film/sheetQuad'
import { film, smooth, span, win } from './film/clock'
import type { FilmLabels } from './film/Film'
import './story.css'
import './film/film.css'

gsap.registerPlugin(ScrollTrigger, SplitText, useGSAP)

// the three.js film is its own chunk: fetched once the hero has painted, mounted once the data is in
const loadFilm = () => import('./film/Film')
const Film = lazy(loadFilm)
const FONTS = 'https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500&family=Instrument+Serif:ital@0;1&display=swap'

type Mode = 'film' | 'video' | 'still'

function hasWebGL() {
  try {
    const c = document.createElement('canvas')
    return !!c.getContext('webgl2')
  } catch {
    return false
  }
}

function lowPower() {
  const n = navigator as Navigator & { deviceMemory?: number }
  const small = window.matchMedia('(max-width: 767px)').matches
  return small && ((n.hardwareConcurrency ?? 8) <= 4 || (n.deviceMemory ?? 8) <= 3)
}

class SceneBoundary extends Component<{ fallback: ReactNode; children: ReactNode; onFail?: () => void }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  componentDidCatch() {
    this.props.onFail?.()
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children
  }
}

const KIND: Record<string, string> = { photo: 'photo', nameplate: 'nameplate', slip: 'slip', voice: 'voice note', meeting: 'meeting', video: 'site walk', whiteboard: 'whiteboard' }
const POSTER = '/story/film-poster.jpg'
const VIDEO = '/story/film'

/** Copy blocks that live on the film: [in, out] on the master progress. */
const BLOCKS: Record<string, [number, number]> = {
  hero: [-1, 0.03],
  turn: [0.072, 0.128],
  rise: [0.205, 0.272],
  explode: [0.318, 0.372],
  layers: [0.39, 0.497],
  m0: [0.528, 0.566],
  m1: [0.566, 0.6],
  m2: [0.6, 0.634],
  m3: [0.634, 0.666],
  m4: [0.666, 0.705],
  walk: [0.728, 0.9],
  resolve: [0.95, 2],
}

export default function StoryPage() {
  const [bundle, setBundle] = useState<Bundle | null>(null)
  const [failed, setFailed] = useState(false)
  const [loaded, setLoaded] = useState(0)
  const [ready, setReady] = useState(false)
  const [sceneFailed, setSceneFailed] = useState(false)
  const [inked, setInked] = useState(false)
  const capture = useMemo(() => new URLSearchParams(window.location.search).has('capture'), [])
  const clean = useMemo(() => new URLSearchParams(window.location.search).has('clean'), [])
  const reduced = useMemo(() => prefersReducedMotion() && !capture, [capture])
  const mode: Mode = useMemo(() => (reduced ? 'still' : !hasWebGL() || lowPower() ? 'video' : 'film'), [reduced])
  const root = useRef<HTMLDivElement>(null)
  const filmRef = useRef<HTMLElement>(null)
  const labels = useRef<FilmLabels>({})
  const codeRef = useRef<HTMLPreElement>(null)
  const trackRef = useRef<HTMLDivElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const hud = useRef<Record<string, HTMLElement | null>>({})
  const sheetRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    document.title = 'Strata: the job site, remembered'
    // display serif + grotesk for the story only; the console keeps Plex
    // (index.html already asks for these on `/`, so this only runs after a client-side route change)
    if (!document.getElementById('fm-fonts')) {
      const l = document.createElement('link')
      l.id = 'fm-fonts'
      l.rel = 'stylesheet'
      l.href = FONTS
      document.head.appendChild(l)
    }
    film.mobile = window.innerWidth < 768
    film.capture = capture
    loadBundle().then((b) => (b ? setBundle(b) : setFailed(true)))
  }, [capture])

  const data = bundle?.data
  const star = data?.star
  const tokens = useMemo(() => (star ? envelopeTokens(star) : []), [star])
  const tokenLen = useMemo(() => tokens.reduce((n, t) => n + t.text.length, 0), [tokens])
  const caps = useMemo(() => data?.captures ?? [], [data])

  // pointer for the desk lamp and the loupe
  useEffect(() => {
    if (mode !== 'film') return
    const move = (e: PointerEvent) => {
      if (e.pointerType === 'touch') return
      film.pointer.tx = (e.clientX / window.innerWidth) * 2 - 1
      film.pointer.ty = -(e.clientY / window.innerHeight) * 2 + 1
      film.pointer.inside = true
    }
    const leave = () => (film.pointer.inside = false)
    window.addEventListener('pointermove', move, { passive: true })
    document.documentElement.addEventListener('pointerleave', leave)
    return () => {
      window.removeEventListener('pointermove', move)
      document.documentElement.removeEventListener('pointerleave', leave)
    }
  }, [mode])

  // fetch the film chunk once the hero has painted, alongside the story data
  useEffect(() => {
    if (mode !== 'film') return
    let id = 0
    const go = () => void loadFilm().catch(() => {})
    const raf = requestAnimationFrame(() => {
      id = window.setTimeout(go, 0)
    })
    return () => {
      cancelAnimationFrame(raf)
      clearTimeout(id)
    }
  }, [mode])

  // until the film is lit, place the HTML sheet with the film's opening camera
  useEffect(() => {
    if (mode !== 'film' || capture) return
    const place = () => {
      const el = sheetRef.current
      const stage = el?.parentElement
      if (!el || !stage || film.lit) return
      const r = stage.getBoundingClientRect()
      el.style.transform = quadMatrix(heroQuad(r.width, r.height, window.innerWidth < 768, film.pointer.x, film.pointer.y))
    }
    place()
    window.addEventListener('resize', place)
    return () => window.removeEventListener('resize', place)
  }, [mode, capture])

  // the hand-over: once the drawing has inked in and the film has its first frames
  const lit = mode === 'film' && ((ready && inked) || capture)
  useEffect(() => {
    film.lit = lit
  }, [lit])

  // paints every film-driven DOM element from one progress value
  const paint = useCallback(
    (p: number) => {
      const el = root.current
      if (!el) return
      el.style.setProperty('--fm-p', p.toFixed(4))
      el.style.setProperty('--scrim', (win(p, 0.06, 0.94, 0.02) * (p > 0.72 && p < 0.9 ? 0.6 : 1)).toFixed(3))
      el.querySelectorAll<HTMLElement>('[data-block]').forEach((b) => {
        const [a, z] = BLOCKS[b.dataset.block!]
        const o = reduced ? 1 : win(p, a, z, 0.012)
        const shown = o > 0.01
        if (b.dataset.o === o.toFixed(3)) return
        b.dataset.o = o.toFixed(3)
        b.style.opacity = o.toFixed(3)
        b.style.transform = reduced ? '' : `translate3d(0, ${((1 - o) * (p < a + 0.02 ? 14 : -10)).toFixed(1)}px, 0)`
        b.style.visibility = shown ? 'visible' : 'hidden'
        b.classList.toggle('on', o > 0.6)
      })
      if (!data) return
      // walk: the day and the capture, nothing else
      const H = hud.current
      const n = caps.length
      const c = caps[Math.max(0, Math.min(n - 1, Math.floor(span(p, 0.725, 0.905) * n)))]
      if (H.walkDay && c && H.walkDay.dataset.id !== c.id) {
        H.walkDay.dataset.id = c.id
        H.walkDay.textContent = siteTime(c.t).day
        H.walkCap!.textContent = `${KIND[c.kind] ?? c.kind}${c.tags[0] ? ` of ${c.tags[0]}` : ''}`
      }
      if (videoRef.current && mode === 'video') {
        const v = videoRef.current
        if (v.duration && Math.abs(v.currentTime - p * v.duration) > 1 / 20) v.currentTime = p * v.duration
      }
    },
    [data, caps, reduced, mode],
  )

  useGSAP(
    () => {
      if (!bundle || !root.current || !filmRef.current) return
      let lenis: Lenis | null = null
      let tick: ((t: number) => void) | null = null
      if (!reduced && !capture) {
        lenis = new Lenis({ lerp: 0.085, wheelMultiplier: 0.85, autoRaf: false })
        lenis.on('scroll', ScrollTrigger.update)
        tick = (t: number) => lenis!.raf(t * 1000)
        gsap.ticker.add(tick)
        gsap.ticker.lagSmoothing(0)
      }

      // the master clock: one ScrollTrigger over the pinned film
      const mm = gsap.matchMedia()
      mm.add({ motion: '(prefers-reduced-motion: no-preference)', still: '(prefers-reduced-motion: reduce)' }, (ctx) => {
        if (ctx.conditions?.still && !capture) {
          paint(1)
          return
        }
        const st = { p: 0 }
        gsap.to(st, {
          p: 1,
          ease: 'none',
          scrollTrigger: { trigger: filmRef.current, start: 'top top', end: 'bottom bottom', scrub: capture ? true : 0.6 },
          onUpdate: () => {
            film.p = st.p
          },
        })
        const draw = () => paint(film.p)
        gsap.ticker.add(draw)
        return () => gsap.ticker.remove(draw)
      })

      // the nav condenses and turns to glass once the hero has scrolled away
      ScrollTrigger.create({
        start: () => window.innerHeight * 0.35,
        end: 'max',
        onToggle: (self) => root.current?.querySelector('.st-nav')?.classList.toggle('is-scrolled', self.isActive),
      })

      // HTML sections after the film
      root.current.querySelectorAll<HTMLElement>('[data-sec]').forEach((el) => {
        const key = el.dataset.sec
        const update = (p: number) => {
          el.style.setProperty('--p', p.toFixed(4))
          if (key === 'envelope' && codeRef.current) {
            const shown = Math.round(tokenLen * span(p, 0.05, 0.8))
            if (codeRef.current.dataset.n !== String(shown)) {
              codeRef.current.dataset.n = String(shown)
              codeRef.current.innerHTML = renderTokens(tokens, shown)
            }
          }
          if (key === 'inputs' && trackRef.current && !film.mobile) {
            const panels = trackRef.current.children.length
            const raw = (panels - 1) * span(p, 0.02, 0.98)
            const i0 = Math.min(panels - 1, Math.floor(raw))
            const f = raw - i0
            const x = -(i0 + smooth(span(f, 0.45, 1)))
            trackRef.current.style.transform = `translate3d(${(x * 100) / panels}%, 0, 0)`
            Array.from(trackRef.current.children).forEach((ch, i) => {
              const local = 1 - Math.min(1, Math.abs(-x - i) * 1.6)
              ;(ch as HTMLElement).style.setProperty('--draw', Math.max(0, local).toFixed(3))
            })
          }
        }
        ScrollTrigger.create({ trigger: el, start: 'top top', end: 'bottom bottom', onUpdate: (s) => update(s.progress), onRefresh: (s) => update(s.progress) })
        if (reduced) update(1)
      })

      // capture hook for the video renderer and the screenshot script
      const w = window as unknown as { __film?: { seek: (p: number) => void; ready: () => boolean } }
      w.__film = {
        seek: (p: number) => {
          const f = filmRef.current!
          const top = f.getBoundingClientRect().top + window.scrollY
          const len = f.offsetHeight - window.innerHeight
          window.scrollTo(0, top + p * len)
          ScrollTrigger.update()
          film.p = p
          film.time = p * 40
          paint(p)
        },
        ready: () => document.documentElement.dataset.film === 'ready',
      }
      requestAnimationFrame(() => ScrollTrigger.refresh())
      return () => {
        mm.revert()
        if (tick) gsap.ticker.remove(tick)
        lenis?.destroy()
      }
    },
    { scope: root, dependencies: [bundle, reduced, capture, paint, tokens, tokenLen] },
  )

  // the one entrance: the headline rises out of a mask as soon as its face has loaded
  // (no waiting on the story data or the film)
  useGSAP(
    () => {
      const el = root.current
      const h = el?.querySelector<HTMLElement>('.fm-hero h1')
      if (!el || !h) return
      // a data attribute on the h1, not a class on the root: React owns the root's className
      if (reduced || capture) {
        h.dataset.in = ''
        return
      }
      let live = true
      const faces = Promise.all([document.fonts.load('400 100px "Instrument Serif"'), document.fonts.load('italic 400 100px "Instrument Serif"')])
      const cap = new Promise((r) => setTimeout(r, 900))
      Promise.race([faces, cap]).then(() => {
        if (!live) return
        const split = SplitText.create(h, { type: 'lines', mask: 'lines', linesClass: 'st-line' })
        h.dataset.in = ''
        gsap.from(split.lines, { yPercent: 105, duration: 1.2, ease: 'expo.out', stagger: 0.1, delay: 0.05 })
        gsap.from('.fm-hero .fm-after', { opacity: 0, y: 8, duration: 0.7, ease: 'power3.out', delay: 0.45, stagger: 0.08 })
      })
      return () => {
        live = false
      }
    },
    { scope: root, dependencies: [reduced, capture] },
  )

  const onReady = useCallback(() => {
    setReady(true)
    document.documentElement.dataset.film = 'ready'
  }, [])
  const onLoad = useCallback((n: number) => setLoaded(n), [])
  const onInked = useCallback(() => setInked(true), [])

  if (failed) {
    return (
      <div className="st st-error">
        <p>
          The story data did not load. Run <code className="mono">uv run python web/src/story/data/export.py</code> and reload.
        </p>
        <a className="st-btn" href="/app">
          Open the site console
        </a>
      </div>
    )
  }

  const seen = caps.find((c) => c.id === 'cap_025') ?? caps.find((c) => c.kind === 'nameplate' && c.tags.includes('CH-4B'))
  const tagBox = seen?.evidence.find((e) => e.excerpt?.startsWith('tag:'))
  const plateBox = seen?.evidence.find((e) => e.excerpt === 'item')
  const decisionEv = star?.evidence?.find((e: { source_kind: string }) => e.source_kind === 'audio')
  const meetingCap = caps.find((c) => decisionEv && c.file === decisionEv.source)
  const meetingWave = meetingCap ? bundle?.waves[meetingCap.id] : undefined
  const action = star?.actions?.[0]
  const panels = inputPanels(caps, bundle?.waves ?? {})
  const levelName = (id: string) => data?.levels.find((l) => l.id === id)
  const SHORT: Record<string, string> = { L1: 'Data halls', L2: 'UPS, batteries', L3: 'Pumps', L4: 'Chiller plant' }
  const nameOf = (id: string) => SHORT[id] ?? levelName(id)?.name.split(' - ')[1] ?? ''
  const showFilm = mode === 'film' && !sceneFailed && !!data
  // below-the-fold media waits until the film has what it needs
  const later = ready || mode !== 'film' || sceneFailed
  const crah = caps.find((c) => c.id === 'cap_029')
  const stillBg = (
    <div className="fm-still" aria-hidden>
      <img src={POSTER} alt="" onError={(e) => ((e.currentTarget as HTMLImageElement).style.display = 'none')} />
      {data && <FallbackStack levels={data.levels} />}
    </div>
  )

  return (
    <div ref={root} className={`st fm-root${reduced ? ' fm-reduced st-reduced' : ''}${capture ? ' fm-capture' : ''}${clean ? ' fm-clean' : ''}${lit ? ' fm-lit' : ''}`} data-mode={mode}>
      <header className="st-nav">
        <a href="/" className="st-mark" aria-label="Strata home">
          <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden>
            <circle cx="5.5" cy="12.5" r="3.6" fill="none" stroke="#8ea3bb" strokeWidth="1.5" />
            <path d="M8.3 9.7l2.6-2.6" stroke="#f2553f" strokeWidth="1.4" strokeLinecap="round" strokeDasharray="1.6 1.6" />
            <circle cx="13" cy="5" r="2.8" fill="currentColor" />
          </svg>
          Strata
        </a>
        <nav>
          <a href="/ask" className="st-link">
            Ask from site
          </a>
          <a href="/app" className="st-btn st-btn-sm">
            Open the site console
          </a>
        </nav>
      </header>

      <section ref={filmRef} className="fm" aria-label="Project Alpha, from drawing to site">
        <div className="fm-stage">
          <div className="fm-canvas" aria-hidden>
            {showFilm ? (
              <SceneBoundary fallback={stillBg} onFail={() => setSceneFailed(true)}>
                <Suspense fallback={null}>
                  <Film data={data!} labels={labels} onReady={onReady} onLoad={onLoad} quality={film.mobile ? 'low' : 'high'} />
                </Suspense>
              </SceneBoundary>
            ) : mode === 'film' && !sceneFailed && !failed ? null /* the HTML sheet stands in while the data loads */ : mode === 'video' ? (
              <video ref={videoRef} className="fm-video" muted playsInline preload="auto" poster={POSTER} onError={() => setSceneFailed(true)}>
                <source src={`${VIDEO}.webm`} type="video/webm" />
                <source src={`${VIDEO}.mp4`} type="video/mp4" />
              </video>
            ) : (
              stillBg
            )}
          </div>

          {/* the drawing on the desk, as HTML until the film takes over, then just the redline */}
          {mode === 'film' && !sceneFailed && (
            <div
              className="fm-sheet"
              aria-hidden
              ref={(el) => {
                sheetRef.current = el
                labels.current.sheet = el
              }}
            >
              <HeroSheet note="Found in 102" sub={crah ? `photo, ${siteTime(crah.t).day}` : 'site photo'} onInked={onInked} capture={capture} />
            </div>
          )}

          {/* labels that follow the scene: short, one per thing */}
          <div className="fm-labels" aria-hidden>
            {['L1', 'L2', 'L3', 'L4'].map((id) => (
              <div key={id} ref={(el) => (labels.current[`lv-${id}`] = el)} className="fm-tag fm-tag-level">
                <span className="mono">{id}</span> {nameOf(id)}
              </div>
            ))}
            <div ref={(el) => (labels.current['st-planned'] = el)} className="fm-tag fm-tag-planned">
              Planned
            </div>
            <div ref={(el) => (labels.current['st-observed'] = el)} className="fm-tag fm-tag-observed">
              Observed
            </div>
            <div ref={(el) => (labels.current['st-decision'] = el)} className="fm-tag fm-tag-decision">
              Decided
            </div>
            <div ref={(el) => (labels.current['m-planned'] = el)} className="fm-pin fm-pin-planned">
              Drawing: level 4
            </div>
            <div ref={(el) => (labels.current['m-seen'] = el)} className="fm-pin">
              Site: level 3
            </div>
            <div ref={(el) => (labels.current['m-decision'] = el)} className="fm-pin fm-pin-decision">
              Said {meetingCap ? siteTime(meetingCap.t).day : 'Thu 4 Mar'}
            </div>
            <div ref={(el) => (labels.current['w-gen'] = el)} className="fm-pin">
              Generator yard
            </div>
            <div ref={(el) => (labels.current['w-tx'] = el)} className="fm-pin">
              Transformer yard
            </div>
            <div ref={(el) => (labels.current['w-dock'] = el)} className="fm-pin">
              Loading dock
            </div>
            <div ref={(el) => (labels.current['w-dh'] = el)} className="fm-pin">
              Data hall 101
            </div>
            <div ref={(el) => (labels.current.cursor = el)} className="fm-cursor mono" />
          </div>

          <div className="fm-scrim" aria-hidden />
          <div className="fm-copy">
            <div className="fm-block fm-hero" data-block="hero">
              <h1>
                <span className="fm-h1-a">The site moved on.</span> <em className="fm-h1-b">The records stayed put.</em>
              </h1>
              <p className="fm-lede fm-after">Strata keeps the plans, the site and what people said as one graph, and shows where they disagree.</p>
              <div className="st-actions fm-after">
                <a href="/app" className="st-btn">
                  Open the site console
                </a>
                <a href="/ask" className="st-btn st-btn-quiet">
                  Ask from site
                </a>
              </div>
            </div>

            <div className="fm-block" data-block="turn">
              <h2>Six drawing sheets</h2>
              <p className="st-body">Read as data: every room, door and tagged unit.</p>
            </div>

            <div className="fm-block" data-block="rise">
              <h2>Every wall comes from a line on the sheet</h2>
            </div>

            <div className="fm-block" data-block="explode">
              <h2>{data?.equipment.length ?? 33} units, where the records put them</h2>
            </div>

            <div className="fm-block" data-block="layers">
              <h2>Planned, observed, decided</h2>
              <p className="st-body">Each thread is a link Strata made between them.</p>
            </div>

            <div className="fm-block fm-moment" data-block="m0">
              <h2>
                On site, <span className="mono">CH-4B</span> sits on level 3
              </h2>
              {later && seen && plateBox && (
                <div className="st-inset">
                  <BoxedPhoto source={seen.file} alt="Nameplate photo of a Trane CenTraVac chiller, tag CH-4B" boxes={tagBox ? [{ bbox: tagBox.bbox!, strong: true }] : []} focus={pad(plateBox.bbox!, 0.04)} />
                </div>
              )}
            </div>
            <div className="fm-block fm-moment" data-block="m1">
              <h2>The drawing says level 4</h2>
            </div>
            <div className="fm-block fm-moment" data-block="m2">
              <h2>
                <span className="st-struck">Wrong location</span>
              </h2>
              <p className="st-body">What a one-photo checker would say.</p>
            </div>
            <div className="fm-block fm-moment" data-block="m3">
              <h2 className="st-quote">“{decisionEv?.excerpt}”</h2>
              {meetingWave && decisionEv && (
                <Waveform
                  peaks={meetingWave.peaks}
                  duration={meetingWave.duration}
                  spans={[{ t0: decisionEv.locator.t_start, t1: decisionEv.locator.t_end, strong: true }]}
                  label="Waveform of the coordination meeting with the cited span marked"
                />
              )}
              <p className="st-body">Said in a meeting three days earlier.</p>
            </div>
            <div className="fm-block fm-moment" data-block="m4">
              <h2>Right on site. The records are stale</h2>
              {action && <p className="st-body">Strata drafts the fix. A person sends it.</p>}
            </div>

            <div className="fm-block fm-walk" data-block="walk">
              <h2>Ten days on site</h2>
              <p className="fm-hud-day" ref={(el) => (hud.current.walkDay = el)}>
                Mon 1 Mar
              </p>
              <p className="fm-hud-cap" ref={(el) => (hud.current.walkCap = el)} />
            </div>

            <div className="fm-block fm-resolve" data-block="resolve">
              <h2 className="st-display">Ask the site what changed</h2>
              <div className="st-actions">
                <a href="/app" className="st-btn">
                  Open the site console
                </a>
                <a href="/ask" className="st-btn st-btn-quiet">
                  Ask from site
                </a>
              </div>
            </div>
          </div>

          {mode === 'film' && !capture && (
            <div className={`fm-loader${ready ? ' done' : ''}`} aria-hidden={ready}>
              <span style={{ ['--l' as string]: Math.min(1, (loaded + (ready ? 1 : 0)) / 7) }} />
            </div>
          )}
        </div>
      </section>

      {/* multimodal in */}
      <section className="st-sec st-tall st-inputs" data-sec="inputs" style={{ height: '380vh' }}>
        <div className="st-sticky st-sticky-clip">
          <h2 className="st-inputs-title">Whatever the site sends becomes a record</h2>
          <div className="st-track" ref={trackRef} style={{ ['--n' as string]: panels.length }}>
            {panels.map((p) => (
              <article key={p.id} className="st-panel">
                <div className="st-panel-media">{p.media}</div>
                <div className="st-panel-text">
                  <h3>{p.title}</h3>
                  {p.body}
                </div>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* what Amber receives */}
      <section className="st-sec st-tall" data-sec="envelope" style={{ height: '220vh' }}>
        <div className="st-sticky st-env">
          <div className="st-env-copy">
            <h2>What Amber receives</h2>
            <p className="st-body">One answer, with its sources. When unsure, it asks.</p>
          </div>
          <pre className="st-code mono" ref={codeRef} aria-label="Envelope returned for the CH-4B finding">
            {reduced ? renderPlain(tokens) : ''}
          </pre>
        </div>
      </section>

      {/* proof: a few numbers in plain words */}
      <section className="st-sec st-proof fm-proof" data-sec="proof">
        <Proof evals={bundle?.evals ?? []} />
      </section>

      {/* close, over the film itself */}
      <section className="st-sec fm-close" data-sec="close">
        <div className="fm-close-media" aria-hidden>
          {reduced ? (
            <img src={POSTER} alt="" />
          ) : (
            <video autoPlay muted loop playsInline preload="none" poster={later ? POSTER : undefined}>
              <source src={`${VIDEO}.webm`} type="video/webm" />
              <source src={`${VIDEO}.mp4`} type="video/mp4" />
            </video>
          )}
        </div>
        <div className="fm-close-in">
          <h2 className="st-display">Ask the site what changed</h2>
          <div className="st-actions">
            <a href="/app" className="st-btn">
              Open the site console
            </a>
            <a href="/ask" className="st-btn st-btn-quiet">
              Ask from site
            </a>
          </div>
        </div>
      </section>
    </div>
  )
}

function pad(b: [number, number, number, number], m: number): [number, number, number, number] {
  return [Math.max(0, b[0] - m), Math.max(0, b[1] - m), Math.min(1, b[2] + m), Math.min(1, b[3] + m)]
}

function renderPlain(tokens: { text: string }[]) {
  return tokens.map((t) => t.text).join('')
}

function inputPanels(caps: Capture[], waves: Bundle['waves']) {
  const by = (id: string) => caps.find((c) => c.id === id)
  const boxes = (c: Capture) => c.evidence.filter((e) => e.bbox && e.excerpt && e.excerpt !== 'item' && !(e.bbox[0] === 0 && e.bbox[2] === 1)).map((e) => ({ bbox: e.bbox! }))
  const out: { id: string; title: string; media: ReactNode; body: ReactNode }[] = []
  const photo = (id: string, title: string, line: string) => {
    const c = by(id)
    if (!c) return
    out.push({ id, title, media: <BoxedPhoto source={c.file} alt={`Capture ${c.file.split('/').pop()}`} boxes={boxes(c)} />, body: <p className="st-body">{line}</p> })
  }
  photo('cap_024', 'A nameplate, read field by field', 'It says 2500 kVA. The order says 3000.')
  photo('cap_006', 'A dented unit at the dock', 'The hold tag becomes a record.')
  photo('cap_003', 'A packing slip, handwriting included', 'Each line is matched to the order.')
  const voice = by('cap_018')
  const vw = voice ? waves[voice.id] : undefined
  if (voice && vw) {
    const spans = voice.evidence.filter((e) => e.t[0] != null)
    out.push({
      id: voice.id,
      title: 'A voice note, cut to the second',
      media: (
        <div className="st-voice">
          <Waveform peaks={vw.peaks} duration={vw.duration} spans={spans.map((e) => ({ t0: e.t[0]!, t1: e.t[1]! }))} height={120} label="Voice note waveform with the cited spans" />
        </div>
      ),
      body: <p className="st-body">Only the decisions are kept, each with its timestamp.</p>,
    })
  }
  const walk = by('cap_030')
  if (walk)
    out.push({
      id: walk.id,
      title: 'A site walk, sampled into frames',
      media: (
        <figure className="st-photo" style={{ aspectRatio: '1400 / 788' }}>
          <div className="st-photo-in">
            <img src="/story/media/WALK_0309_0900_2.2.webp" alt="Keyframe from the site walk video over the generator yard" loading="lazy" />
          </div>
        </figure>
      ),
      body: <p className="st-body">{walk.obs} observations from one video.</p>,
    })
  return out
}

function Proof({ evals }: { evals: EvalReport[] }) {
  const held = evals.find((e) => e.project_id === 'bravo' && /after/i.test(e.label ?? ''))
  if (!held) return null
  const f = held.findings
  const items = [
    { n: `${f.matched} of ${f.expected}`, t: 'problems found on a project it had never seen' },
    { n: String(f.predicted - f.matched), t: 'false alarms' },
    { n: String(held.hallucination_audit.violations ?? 0), t: 'made-up facts or citations' },
  ]
  return (
    <div className="fm-proof-in">
      <h2>How often it is right</h2>
      <div className="fm-proof-grid">
        {items.map((it) => (
          <div key={it.t} className="fm-stat">
            <p className="fm-stat-n">{it.n}</p>
            <p className="fm-stat-t">{it.t}</p>
          </div>
        ))}
      </div>
    </div>
  )
}
