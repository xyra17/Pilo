import { useEffect, useState, useSyncExternalStore } from 'react'
import { api, ApiError, errorText, request } from './net'
import type { Config } from './types'

export type VoiceTurn = {
  speech_mode: Config['speech_mode']
  practice_scene?: number
  canPlay: () => boolean
}
export type Scene = { topic: string; line: string; meaning: string; example: string }
type Capabilities = {
  neural: boolean
  actor: boolean
  samples: boolean
  system: boolean
  asr: boolean
  scenes: Scene[]
}
export function useVoiceInfo() {
  const [info, set] = useState<Capabilities | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    api<Capabilities>('/voice', 'GET', undefined, controller.signal)
      .then(set)
      .catch(() => {
        if (!controller.signal.aborted)
          set({ neural: false, actor: false, samples: false, system: false, asr: false, scenes: [] })
      })
    return () => controller.abort()
  }, [])
  return info
}

type Reading = { id: string; loading: boolean }
type Job = {
  controller: AbortController
  player?: HTMLAudioElement
  url?: string
  browser?: boolean
  audio?: AudioContext
}
let active: Job | undefined
let reading: Reading | null = null
const listeners = new Set<() => void>()
function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}
function update(value: Reading | null) {
  reading = value
  listeners.forEach((listener) => listener())
}
export const useReading = () => useSyncExternalStore(subscribe, () => reading)
export const isSpeaking = () => !!active

function release(job: Job) {
  const player = job.player
  if (player) {
    player.onended = player.onplaying = player.onerror = null
    player.pause()
    player.removeAttribute('src')
    job.player = undefined
  }
  if (job.url) URL.revokeObjectURL(job.url)
  job.url = undefined
}
export function stopSpeaking(id?: string) {
  if (!active || (id && reading?.id !== id)) return
  const job = active
  active = undefined
  job.controller.abort()
  release(job)
  void job.audio?.close().catch(() => {})
  if (job.browser) window.speechSynthesis?.cancel()
  update(null)
}
window.addEventListener('pagehide', () => stopSpeaking())
window.addEventListener('pilo-hide', () => stopSpeaking())
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stopSpeaking()
})

function clean(text: string) {
  return text
    .replace(/\x60\x60\x60[\s\S]*?(?:\x60\x60\x60|$)/g, ' ')
    .replace(/!?\[([^\]]*)\]\([^)]+\)/g, '$1')
    .replace(/https?:\/\/\S+/gi, ' ')
    .replace(/[*#>_~|\x60]/g, '')
    .replace(/[ \t]+/g, ' ')
    .trim()
}
export function practiceLine(text: string) {
  const line = clean(text).match(
    /[A-Za-z]+(?:['’\-][A-Za-z]+)*(?:[, ]+[A-Za-z]+(?:['’\-][A-Za-z]+)*){2,}[.!?]?/g,
  )
  return line?.find((s) => s.length <= 130 && /[.!?]$/.test(s)) || line?.find((s) => s.length <= 100) || ''
}

// One phrase to start, then at most one small segment prefetched while its predecessor plays.
export function chunks(text: string, connected = false) {
  const result: string[] = []
  for (let line of clean(text).split(/(?<=[。！？!?])|(?<=\.)(?=\s|$)|\n+/)) {
    line = line.trim()
    while (line) {
      const chinese = /[一-鿿]/.test(line.slice(0, 86))
      const limit = chinese ? (result.length ? 54 : 30) : result.length ? 160 : 98
      let cut = line.length
      if (cut > limit) {
        const part = line.slice(0, limit)
        const end = Math.max(...[' ', '，', ',', '；', ';', '、'].map((c) => part.lastIndexOf(c) + 1))
        cut = end >= limit / 3 ? end : limit
        if (/[a-z]$/i.test(line.slice(0, cut)) && /[a-z]/i.test(line[cut])) {
          const tail = line.slice(cut).match(/^[a-z]{1,20}(?![a-z])/i)
          if (tail) cut += tail[0].length
        }
      }
      const part = line.slice(0, cut).trim()
      line = line.slice(cut).trim()
      if (/[一-鿿a-z0-9]/i.test(part)) result.push(part)
    }
  }
  if (!connected) return result
  // A single performance for short mixed-language replies. Retain the upper bound for long turns.
  const phrases: string[] = []
  for (const sentence of result) {
    const previous = phrases.at(-1)
    const joined = previous ? previous + ' ' + sentence : sentence
    if (
      previous &&
      joined.replace(/[一-鿿]/g, 'xxx').length <= 159 &&
      (joined.match(/[。!?！？]/g)?.length || 0) <= 6
    )
      phrases[phrases.length - 1] = joined
    else phrases.push(sentence)
  }
  return phrases
}

export const timbres = [
  { key: 'bubble', title: '泡泡', feel: '云朵精灵', group: '动画角色' },
  { key: 'mochi', title: '糯米', feel: '毛绒小兽', group: '动画角色' },
  { key: 'pip', title: '叮咚', feel: '发条玩具', group: '动画角色' },
  { key: 'original', title: '初声', feel: '原版泡泡', group: '经典声线' },
  { key: 'star', title: '星星', feel: '灵动中性', group: '经典声线' },
  { key: 'cloud', title: '云朵', feel: '轻柔明亮', group: '经典声线' },
  { key: 'pine', title: '松木', feel: '温暖低缓', group: '经典声线' },
] as const
export const isActor = (key: Config['voice_preset']) =>
  key === 'bubble' || key === 'mochi' || key === 'pip' || key === 'original'

type Options = {
  id: string
  text: string
  cfg: Config
  notify: (message: string) => void
  mood?: string
  slower?: boolean
}
export function say({ id, text, cfg, notify, mood = '平静', slower = false }: Options) {
  const toggle = reading?.id === id
  stopSpeaking()
  if (toggle) return
  const voice = cfg.voice_preset || 'bubble'
  const queue = chunks(text, isActor(voice))
  if (!queue.length) {
    notify('这段内容没有可朗读的文字')
    return
  }
  const job: Job = { controller: new AbortController() }
  const { signal } = job.controller
  active = job
  update({ id, loading: true })
  const feel = cfg.expressive ? mood : '平静'
  const rate = Math.min(2, Math.max(0.5, slower ? Math.min(cfg.speech_rate * 0.8, 0.87) : cfg.speech_rate))
  const live = isActor(voice) && rate === 1 && typeof AudioContext !== 'undefined'
  function fail(error: unknown) {
    if (signal.aborted) return
    stopSpeaking(id)
    notify(
      error instanceof DOMException && error.name === 'NotAllowedError'
        ? '浏览器暂停了声音，点朗读再试一次。'
        : errorText(error),
    )
  }
  function browserSpeech() {
    const speech = window.speechSynthesis
    const local = speech?.getVoices().filter((v) => v.localService) || []
    const zh =
      local.find((v) => v.voiceURI === cfg.voice && /^(zh|cmn)/i.test(v.lang)) ||
      local.find((v) => /^(zh-CN|cmn)/i.test(v.lang))
    const en = local.find((v) => /^en-US/i.test(v.lang)) || local.find((v) => /^en/i.test(v.lang))
    const runs = queue
      .flatMap((t) => t.match(/[a-z][a-z'’\-]*(?:[ ,]+[a-z][a-z'’\-]*)*[.?!,]?|[^a-z]+/gi) || [])
      .filter((t) => /[一-鿿a-z0-9]/i.test(t))
    if (!speech || runs.some((t) => !(/[a-z]/i.test(t) ? en : zh))) return false
    job.browser = true
    function play() {
      if (signal.aborted) return
      const run = runs.shift()
      if (!run) return stopSpeaking(id)
      const chosen = (/[a-z]/i.test(run) ? en : zh)!
      const phrase = new SpeechSynthesisUtterance(run.replace(/\bPilo\b/gi, 'Pie-low'))
      phrase.voice = chosen
      phrase.lang = chosen.lang
      phrase.rate =
        rate * (chosen === en ? 0.92 : 1) * (feel === '倾听' ? 0.91 : feel === '雀跃' ? 1.05 : 1)
      phrase.pitch = feel === '倾听' ? 0.97 : feel === '雀跃' ? 1.06 : 1
      phrase.onstart = () => {
        if (!signal.aborted) update({ id, loading: false })
      }
      phrase.onend = play
      phrase.onerror = () => fail(new Error('这次朗读未完成'))
      speech.speak(phrase)
    }
    play()
    return true
  }
  if (cfg.voice && voice === 'system' && browserSpeech()) return
  async function fetchPart(i: number) {
    try {
      const res = await request(
        '/speak',
        'POST',
        {
          text: queue[i],
          rate,
          mood: feel,
          voice,
          tone: voice === 'bubble' ? cfg.bubble_tone : undefined,
          stream: live,
        },
        signal,
      )
      if (res.headers.get('X-Pilo-Format') === 's16le-24000' && res.body)
        return { stream: res.body, tempo: Number(res.headers.get('X-Pilo-Tempo')) || 1 }
      const backend = res.headers.get('X-Pilo-Voice')
      if (!i && !signal.aborted && isActor(voice) && backend && backend !== voice)
        notify(backend === 'system' ? '这次使用 Mac 系统声音。' : '动画声线暂时不可用，这次用星星朗读。')
      return { blob: await res.blob() }
    } catch (error) {
      return { error }
    }
  }
  async function playStream(stream: ReadableStream<Uint8Array>, tempo: number, i: number) {
    const ctx = (job.audio ||= new AudioContext())
    if (ctx.state === 'suspended') await ctx.resume()
    if (signal.aborted) return
    const input = stream.getReader()
    let until = 0,
      carry: number | undefined,
      started = false,
      next: ReturnType<typeof fetchPart> | undefined
    let last: AudioBufferSourceNode | undefined
    try {
      while (!signal.aborted) {
        const { done, value } = await input.read()
        if (done || signal.aborted) break
        let bytes = value
        if (carry !== undefined) {
          bytes = new Uint8Array(value.length + 1)
          bytes[0] = carry
          bytes.set(value, 1)
        }
        carry = bytes.length % 2 ? bytes.at(-1) : undefined
        const count = Math.floor(bytes.length / 2)
        if (!count) continue
        const buffer = ctx.createBuffer(1, count, 24000)
        const samples = buffer.getChannelData(0)
        const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
        for (let n = 0; n < count; n++) samples[n] = view.getInt16(n * 2, true) / 32768
        const source = ctx.createBufferSource()
        source.buffer = buffer
        source.playbackRate.value = tempo
        source.connect(ctx.destination)
        const start = Math.max(until, ctx.currentTime + (started ? 0.012 : 0.085))
        source.start(start)
        until = start + buffer.duration / tempo
        last = source
        if (!started) {
          started = true
          update({ id, loading: false })
        }
      }
    } finally {
      input.releaseLock()
    }
    if (signal.aborted) return
    if (!last || carry !== undefined) throw new Error('这段声音没有完整生成。')
    if (i + 1 < queue.length) next = fetchPart(i + 1)
    const finish = () => {
      if (signal.aborted) return
      if (next) void play(i + 1, next).catch(fail)
      else stopSpeaking(id)
    }
    if (until <= ctx.currentTime) finish()
    else last.onended = finish
  }
  async function play(i: number, pending: ReturnType<typeof fetchPart>) {
    const result = await pending
    if (signal.aborted) return
    if (result.stream) {
      release(job)
      return playStream(result.stream, result.tempo, i)
    }
    if (!result.blob) {
      if (!i && result.error instanceof ApiError && result.error.code === 503 && browserSpeech()) return
      fail(result.error)
      return
    }
    release(job)
    job.url = URL.createObjectURL(result.blob)
    const player = new Audio(job.url)
    job.player = player
    let next: ReturnType<typeof fetchPart> | undefined
    player.onplaying = () => {
      if (signal.aborted) return
      update({ id, loading: false })
      if (!next && i + 1 < queue.length) next = fetchPart(i + 1)
    }
    player.onended = () => {
      if (signal.aborted) return
      if (i + 1 === queue.length) return stopSpeaking(id)
      void play(i + 1, next || fetchPart(i + 1)).catch(fail)
    }
    player.onerror = () => fail(new Error('这段语音没有播放成功'))
    await player.play()
  }
  void play(0, fetchPart(0)).catch(fail)
}
