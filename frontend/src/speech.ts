/* Browser narration (Web Speech API) and voice input helpers.
   These work without any server setup. Support depends on the browser. */

export function speechSupported(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
}

let currentUtterance: SpeechSynthesisUtterance | null = null

export function stopSpeaking() {
  if (speechSupported()) {
    window.speechSynthesis.cancel()
    currentUtterance = null
  }
}

export function speak(text: string, langCode = 'en', opts: { onEnd?: () => void; onError?: (msg: string) => void; voiceName?: string } = {}) {
  if (!speechSupported()) {
    opts.onError?.('This browser does not support speech narration. Try Chrome, Edge or Safari.')
    return
  }
  stopSpeaking()
  const u = new SpeechSynthesisUtterance(text)
  const voices = window.speechSynthesis.getVoices()
  const langPrefix = langCode === 'ta' ? 'ta' : langCode === 'hi' ? 'hi' : langCode === 'de' ? 'de' : 'en'
  const match = voices.find((v) => v.lang.toLowerCase().startsWith(langPrefix))
  if (match) u.voice = match
  u.lang = langPrefix
  u.rate = 0.98
  u.onend = () => {
    currentUtterance = null
    opts.onEnd?.()
  }
  u.onerror = (ev: any) => {
    currentUtterance = null
    if (ev?.error !== 'interrupted' && ev?.error !== 'canceled') {
      opts.onError?.(`Speech narration failed: ${ev?.error || 'unknown error'}`)
    }
  }
  currentUtterance = u
  window.speechSynthesis.speak(u)
}

export function isSpeaking(): boolean {
  return speechSupported() && window.speechSynthesis.speaking
}

type SpeechRecognitionLike = any

export function sttSupported(): boolean {
  if (typeof window === 'undefined') return false
  const w = window as any
  return !!(w.SpeechRecognition || w.webkitSpeechRecognition)
}

/** Start one-shot speech recognition. Calls onResult with final text. */
export function listen(onResult: (text: string) => void, onError: (msg: string) => void, langCode = 'en'): (() => void) | null {
  const w = window as any
  const Ctor: SpeechRecognitionLike = w.SpeechRecognition || w.webkitSpeechRecognition
  if (!Ctor) {
    onError('This browser does not support voice input. Use Chrome or Edge, or type your question.')
    return null
  }
  const rec = new Ctor()
  rec.lang = langCode === 'ta' ? 'ta-IN' : langCode === 'hi' ? 'hi-IN' : langCode === 'de' ? 'de-DE' : 'en-US'
  rec.interimResults = false
  rec.maxAlternatives = 1
  rec.onresult = (event: any) => {
    const text = Array.from(event.results as ArrayLike<any>)
      .map((r: any) => r[0]?.transcript || '')
      .join(' ')
      .trim()
    if (text) onResult(text)
  }
  rec.onerror = (event: any) => {
    const err = event?.error || 'unknown'
    const msg = err === 'not-allowed' || err === 'service-not-allowed'
      ? 'Microphone permission was denied. Allow microphone access and try again.'
      : err === 'no-speech'
        ? 'No speech was detected. Try again.'
        : `Voice input failed: ${err}`
    onError(msg)
  }
  try {
    rec.start()
  } catch {
    onError('Voice input could not start. Try again.')
    return null
  }
  return () => {
    try { rec.stop() } catch { /* ignore */ }
  }
}
