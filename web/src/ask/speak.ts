// Spoken reply through the Web Speech API. The mute preference survives reloads.
import { useSyncExternalStore } from 'react'

const KEY = 'strata.ask.voice'
const listeners = new Set<() => void>()

function readVoiceOn(): boolean {
  try {
    return localStorage.getItem(KEY) !== 'off'
  } catch {
    return true
  }
}

export function setVoiceOn(on: boolean) {
  try {
    localStorage.setItem(KEY, on ? 'on' : 'off')
  } catch {
    /* storage blocked */
  }
  if (!on) stopSpeaking()
  listeners.forEach((l) => l())
}

export function useVoiceOn() {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    readVoiceOn,
    () => true,
  )
}

export const canSpeak = () => typeof window !== 'undefined' && 'speechSynthesis' in window

export function stopSpeaking() {
  if (canSpeak()) window.speechSynthesis.cancel()
  setKey(null)
}

/** Room names a person would say, from planned/rooms.csv. */
export const ROOM_NAMES: Record<string, string> = {
  'L1-DH-101': 'Data Hall 101',
  'L1-DH-102': 'Data Hall 102',
  'L1-ELEC-110': 'switchgear room 110',
  'L1-ELEC-111': 'main electrical room 111',
  'L1-DOCK-120': 'the loading dock',
  'L2-UPS-201': 'UPS room 201',
  'L2-UPS-202': 'UPS room 202',
  'L2-BATT-203': 'battery room 203',
  'L2-BATT-204': 'battery room 204',
  'L3-MECH-301': 'pump room 301',
  'L3-MECH-302': 'mechanical room 302',
  'L4-MECH-401': 'chiller plant 401',
  'L4-MECH-402': 'chiller plant 402',
  'SITE-YARD-GEN': 'the generator yard',
  'SITE-YARD-TX': 'the transformer yard',
  'SITE-LAYDOWN-A': 'laydown area A',
  'SITE-GATE-1': 'gate 1',
  'WH-BAY-01': 'warehouse bay 1',
  'WH-BAY-02': 'warehouse bay 2',
  'WH-BAY-03': 'warehouse bay 3',
}

/** Turns ids and symbols into words a speech engine reads well. */
export function speakable(s: string) {
  return s
    .replace(/\b[A-Z]{1,4}\d?-[A-Z0-9-]+\b/g, (id) => ROOM_NAMES[id] ?? id.replace(/-/g, ' '))
    .replace(/\(([^)]*)\)/g, ', $1,')
    .replace(/[“”"]/g, '')
    .replace(/&/g, ' and ')
    .replace(/\s+/g, ' ')
    .trim()
}

function pickVoice(): SpeechSynthesisVoice | null {
  const vs = window.speechSynthesis.getVoices()
  const en = vs.filter((v) => v.lang?.toLowerCase().startsWith('en'))
  return en.find((v) => /samantha|daniel|google us english/i.test(v.name)) ?? en.find((v) => v.localService) ?? en[0] ?? null
}

let speakingKey: string | null = null
const speakListeners = new Set<() => void>()
const setKey = (k: string | null) => {
  speakingKey = k
  speakListeners.forEach((l) => l())
}

/** Speaks `text`. Without `force` it respects the spoken-replies preference. */
export function speakNow(key: string, text: string, force = false) {
  if (!canSpeak() || !text || (!force && !readVoiceOn())) return
  const synth = window.speechSynthesis
  synth.cancel()
  const u = new SpeechSynthesisUtterance(text)
  const v = pickVoice()
  if (v) u.voice = v
  u.lang = v?.lang ?? 'en-US'
  u.onstart = () => setKey(key)
  const done = () => speakingKey === key && setKey(null)
  u.onend = done
  u.onerror = done
  synth.speak(u)
}

/** Which answer is being read aloud right now, if any. */
export function useSpeakingKey() {
  return useSyncExternalStore(
    (l) => {
      speakListeners.add(l)
      return () => speakListeners.delete(l)
    },
    () => speakingKey,
    () => null,
  )
}
