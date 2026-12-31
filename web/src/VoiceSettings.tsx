import { useEffect, useState } from 'react'
import { Check, ChevronDown, LoaderCircle, Play, Square } from 'lucide-react'
import { usePilo } from './context'
import { Action, Field, Pilo, Segments, Switch, lookFor } from './ui'
import { isActor, say, stopSpeaking, timbres, useReading, useVoiceInfo } from './speech'
import type { Config } from './types'

export const samples = {
  中英: ['嘿，你回来啦！我是 Pilo。', 'How was your day?'],
  中文: ['嗨，我是 Pilo。', '今天过得怎么样呀？'],
  英文: ["Hi, I'm Pilo.", 'How was your day?'],
  好奇: ['咦？云朵怎么会打喷嚏呀？', '嘿嘿，好痒！'],
  安慰: ['嗯，我在呢。', '咱们先歇一会儿，好不好？'],
}
const explanation = {
  中文: '平时用中文聊天，想听英文时直接告诉 Pilo。',
  日常双语: '中文聊日常，偶尔穿插一句简单英语。你说英文，我也说英文。',
  英语陪练: '用生活短句聊下去。卡住了就说中文，我们一次练一句。',
}
const waves = [
  [5, 10, 19, 9, 14, 27, 20, 9, 5, 16, 22, 9, 4],
  [5, 12, 20, 11, 6, 17, 25, 15, 8, 5, 13, 8, 4],
  [4, 7, 11, 16, 21, 17, 12, 8, 13, 17, 11, 6, 4],
  [5, 8, 13, 17, 10, 5, 8, 12, 17, 13, 7, 8, 4],
]
type Tone = (typeof timbres)[number]
const previewId = 'voice-preview'
export default function VoiceSettings() {
  const { cfg, save, notify } = usePilo()
  const info = useVoiceInfo()
  const reading = useReading()
  const listening = reading?.id === previewId
  const [sample, setSample] = useState<keyof typeof samples>('中英')
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([])
  const [wake, change] = useState(cfg.wake)
  const [rate, setRate] = useState(cfg.speech_rate)
  const saved = cfg.voice_preset || 'bubble'
  const [trial, setTrial] = useState<Tone['key'] | null>(null)
  const [toneTrial, setToneTrial] = useState<Config['bubble_tone'] | null>(null)
  const savedTone = cfg.bubble_tone || '中性'
  const tone = toneTrial ?? savedTone
  const choices = timbres.filter(
    (v) => !info || (isActor(v.key) ? info.actor || info.samples : info.neural),
  )
  const style = trial ?? saved
  const changed = style !== saved || (style === 'bubble' && tone !== savedTone)
  const current = choices.find((v) => v.key === style)
  const group = current?.group ?? choices[0]?.group
  const visible = choices.filter((v) => v.group === group)
  const availability = !info
    ? '正在检查本机声音'
    : isActor(style)
      ? info.actor
        ? '动画配音 · 本机'
        : '动画配音 · 仅示范'
      : style === 'system' || !info.neural
        ? '系统声音'
        : '本机双语合成'
  useEffect(() => {
    const speech = window.speechSynthesis
    function load() {
      setVoices(speech?.getVoices().filter((v) => v.localService && /^(zh|cmn)/i.test(v.lang)) || [])
    }
    load()
    speech?.addEventListener('voiceschanged', load)
    return () => {
      stopSpeaking(previewId)
      speech?.removeEventListener('voiceschanged', load)
    }
  }, [])
  useEffect(() => setRate(cfg.speech_rate), [cfg.speech_rate])
  const select = (voice: string) => {
    stopSpeaking(previewId)
    setTrial(null)
    setToneTrial(null)
    const choice = timbres.find((v) => v.key === voice)
    void save(
      choice
        ? { voice_preset: choice.key }
        : { voice_preset: 'system', voice: voice === 'system' ? '' : voice },
    ).catch(() => {})
  }
  function audition(voice: Config['voice_preset'], nextTone = tone) {
    if (listening && style === voice && nextTone === tone) return stopSpeaking(previewId)
    stopSpeaking(previewId)
    setTrial(voice === 'system' || voice === saved ? null : voice)
    setToneTrial(voice === 'bubble' && nextTone !== savedTone ? nextTone : null)
    say({
      id: previewId,
      text: samples[sample].join('\n'),
      cfg: { ...cfg, speech_rate: rate, voice_preset: voice, bubble_tone: nextTone },
      notify,
      mood: sample === '安慰' ? '倾听' : '好奇',
    })
  }
  function browse(target: Tone['group']) {
    if (target === group) return
    stopSpeaking(previewId)
    setToneTrial(null)
    const options = choices.filter((v) => v.group === target)
    setTrial(options.some((v) => v.key === saved) ? null : (options[0]?.key ?? null))
  }
  function saveRate() {
    if (rate !== cfg.speech_rate) void save({ speech_rate: rate }).catch(() => setRate(cfg.speech_rate))
  }
  return (
    <>
      <div className="voice-heading">
        <h2>声音</h2>
        <span>{availability}</span>
      </div>
      <section
        className={'voice-preview' + (listening ? ' is-speaking' : '')}
        data-tone={style}
        aria-label="声音试听"
      >
        <Pilo avatar={lookFor(cfg.avatar, cfg.ink_pose, '倾听')} alt="" />
        <div className="preview-copy">
          <div className="audition-name" aria-live="polite">
            {current?.title ?? '系统声音'}
            <span>{!changed ? '正在使用' : listening ? '试听中' : '待选'}</span>
          </div>
          <div className="preview-quote" aria-live="polite">
            {samples[sample].map((line) => (
              <span key={line} lang={/^[a-z]/i.test(line) ? 'en' : 'zh-CN'}>
                {line}
              </span>
            ))}
          </div>
          <div className="preview-controls">
            <button
              className="preview-play"
              aria-label={listening ? '停止试听' : '试听'}
              onClick={() => audition(style)}
            >
              {listening ? reading.loading ? <LoaderCircle className="spin" /> : <Square /> : <Play />}
              {listening ? '停止' : '试听'}
            </button>
            <label className="sample-select">
              <select
                aria-label="试听台词"
                value={sample}
                onChange={(e) => {
                  stopSpeaking(previewId)
                  setSample(e.target.value as keyof typeof samples)
                }}
              >
                {Object.keys(samples).map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
              <ChevronDown />
            </label>
          </div>
        </div>
      </section>
      {info && !choices.length ? (
        <p>这台 Mac 暂时没有 Pilo 声音包。可以先用系统声音，中文和英文会分别选择本地发音人。</p>
      ) : (
        <div className="voice-cast">
          <div className="wardrobe-tabs voice-groups" role="group" aria-label="声线分组">
            {(['动画角色', '经典声线'] as const).map((category) =>
              choices.some((v) => v.group === category) ? (
                <button key={category} aria-pressed={group === category} onClick={() => browse(category)}>
                  {category}
                </button>
              ) : null,
            )}
            {changed ? (
              <Action
                className="adopt-voice"
                run={async () => {
                  const key = style
                  await save({ voice_preset: key, ...(key === 'bubble' ? { bubble_tone: tone } : {}) })
                  setTrial((voice) => (voice === key ? null : voice))
                  setToneTrial((draft) => (draft === tone ? null : draft))
                  notify('换好声音啦')
                }}
              >
                用这个声音
              </Action>
            ) : (
              <span>点声线试听</span>
            )}
          </div>
          <div className="timbres" role="group" aria-label="Pilo 声线" data-count={visible.length}>
            {visible.map(({ key, title, feel }, i) => (
              <button
                key={key}
                aria-pressed={style === key}
                data-tone={key}
                aria-label={title + '，' + feel}
                onClick={() => audition(key)}
                disabled={!info}
              >
                <span
                  className={
                    'voice-bars' + (listening && key === style && !reading.loading ? ' moving' : '')
                  }
                  aria-hidden="true"
                >
                  {waves[i].map((h, j) => (
                    <i key={j} style={{ height: h, animationDelay: -j * 0.15 + 's' }} />
                  ))}
                </span>
                <span>
                  <strong>{title}</strong>
                  <small>{feel}</small>
                </span>
                {saved === key && <Check className="voice-check" aria-label="正在使用" />}
              </button>
            ))}
          </div>
          {style === 'bubble' && current && (
            <div className="bubble-register">
              <span>泡泡音色</span>
              <Segments
                label="泡泡音色"
                choices={['清亮', '中性', '温润']}
                value={tone}
                onChange={(value) => audition('bubble', value as Config['bubble_tone'])}
              />
            </div>
          )}
        </div>
      )}
      {isActor(style) && info && !info.actor && info.samples && (
        <p className="voice-note">
          本机可以播放角色示范和开场白。即时回复会用{info.neural ? '星星' : '系统声音'}朗读。
        </p>
      )}
      <div className="speaking-style">
        <h3>对话语言</h3>
        <Segments
          label="对话语言"
          value={cfg.speech_mode}
          choices={Object.keys(explanation)}
          onChange={(mode) => save({ speech_mode: mode as Config['speech_mode'] })}
        />
        <p>{explanation[cfg.speech_mode]}</p>
      </div>
      <div className="setting-row voice-rate">
        <strong>语速</strong>
        <input
          aria-label="语速"
          type="range"
          min=".5"
          max="2"
          step=".05"
          value={rate}
          aria-valuetext={rate + ' 倍'}
          onChange={(e) => {
            stopSpeaking(previewId)
            setRate(Number(e.target.value))
          }}
          onPointerUp={saveRate}
          onKeyUp={saveRate}
          onBlur={saveRate}
        />
        <button
          title="恢复正常语速"
          aria-label="恢复正常语速"
          onClick={() => {
            stopSpeaking(previewId)
            setRate(1)
            void save({ speech_rate: 1 }).catch(() => setRate(cfg.speech_rate))
          }}
        >
          {rate.toFixed(2).replace(/0$/, '')}×
        </button>
      </div>
      <Switch
        label="跟随语气调整声音"
        sub="倾听时放慢语速，分享好消息时轻快一点。"
        checked={cfg.expressive}
        onChange={(expressive) => save({ expressive })}
      />
      <Switch
        label="自动朗读回答"
        sub="语音对话中默认朗读。打开后，文字聊天也会出声。"
        checked={cfg.speak}
        onChange={(speak) => save({ speak })}
      />
      <details className="voice-advanced">
        <summary>唤醒词与系统声音</summary>
        <Field label="唤醒词" hint="只在语音对话中开启「仅在叫我时回应」后生效。">
          <input maxLength={12} value={wake} onChange={(e) => change(e.target.value)} />
        </Field>
        <div className="actions end">
          <Action
            disabled={!wake.trim() || wake.trim() === cfg.wake}
            run={() => save({ wake: wake.trim() })}
          >
            保存唤醒词
          </Action>
        </div>
        <Field label="朗读声音" hint="这里直接切换朗读声音。Pilo 的角色可说中英文。系统声音会随语言切换。">
          <span className="select-wrap">
            <select
              aria-label="朗读声音"
              value={
                saved !== 'system'
                  ? saved
                  : voices.some((v) => v.voiceURI === cfg.voice)
                    ? cfg.voice
                    : 'system'
              }
              onChange={(e) => select(e.target.value)}
            >
              {info &&
                choices.map((v) => (
                  <option value={v.key} key={v.key}>
                    Pilo · {v.title}
                  </option>
                ))}
              <option value="system">Mac 系统声音</option>
              {voices.map((v) => (
                <option key={v.voiceURI} value={v.voiceURI}>
                  {v.name} · {v.lang}
                </option>
              ))}
            </select>
            <ChevronDown />
          </span>
        </Field>
      </details>
    </>
  )
}
