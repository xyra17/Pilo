import { useEffect, useRef, useState } from 'react'
import {
  ArrowUp,
  Check,
  ChevronDown,
  Languages,
  Mic,
  MicOff,
  PhoneOff,
  Radio,
  RotateCw,
  Square,
  Volume2,
  X,
} from 'lucide-react'
import { usePilo } from './context'
import { post, errorText } from './net'
import { IconButton, Pilo, lookFor } from './ui'
import { isActor, isSpeaking, say, stopSpeaking, useReading, useVoiceInfo, type VoiceTurn } from './speech'

function afterWake(text: string, word: string) {
  const lower = text.toLocaleLowerCase()
  const key = word.toLocaleLowerCase()
  if (key === 'pilo') {
    // Speech recognition can approximate the English name in either writing system.
    // Match only a salutation, never change an ordinary dictation or a conversation transcript.
    const call = text.match(
      /^(?:(?:hey|hi|hello|嗨|嘿|你好)[，。！？,.!?\s]*)?(?:pilo|pylo|pailo|pie[ -]?low|派洛|派罗|拍楼|派楼|派囉|派羅|拍樓)(?![a-z])/i,
    )
    return call ? text.slice(call[0].length).replace(/^[\s，。！、,!?：:]+/, '') : null
  }
  const index = lower.indexOf(key)
  return index < 0 ? null : text.slice(index + word.length).replace(/^[\s，。！、,!?：:]+/, '')
}

type Props = {
  single: boolean
  setSingle: (b: boolean) => void
  send: (s: string, voice: VoiceTurn) => Promise<void>
  insert: (s: string) => void
  stop: () => void
}
export default function Voice(props: Props) {
  const { cfg, notify, setVoiceActive, busy } = usePilo()
  const info = useVoiceInfo()
  const reading = useReading()
  const [stage, setStage] = useState('准备中'),
    [level, setLevel] = useState(0),
    [wake, setWake] = useState(false),
    [paused, setPaused] = useState(false),
    [speech, setSpeech] = useState('')
  const [started, start] = useState(props.single)
  const [practice, setPractice] = useState(!props.single && cfg.speech_mode === '英语陪练')
  const [choice, setChoice] = useState(0)
  const [hint, setHint] = useState(false)
  const [typed, setTyped] = useState('')
  const [answered, setAnswered] = useState(false)
  const [language, setLanguage] = useState('auto')
  const [days] = useState(() => {
    const today = new Date()
    return Math.floor(Date.UTC(today.getFullYear(), today.getMonth(), today.getDate()) / 86400000)
  })
  const index = info?.scenes.length ? (days + choice) % info.scenes.length : 0
  const scene = info?.scenes[index]
  const epoch = useRef(0)
  const running = useRef(false),
    discard = useRef(false),
    wakeMode = useRef(false),
    oneReplyUntil = useRef(0),
    last = useRef({ ...props, busy, paused, cfg, language, practice, index, scene })
  last.current = { ...props, busy, paused, cfg, language, practice, index, scene }
  const record = useRef<MediaRecorder | null>(null)
  useEffect(() => {
    if (!props.single && info?.actor && isActor(cfg.voice_preset)) {
      const request = new AbortController()
      post('/voice/warm', undefined, request.signal).catch(() => {})
      return () => request.abort()
    }
  }, [props.single, info?.actor, cfg.voice_preset])
  useEffect(() => {
    discard.current = false
    stopSpeaking()
    return () => {
      discard.current = true
      epoch.current++
      stopSpeaking()
    }
  }, [])
  function close() {
    discard.current = true
    epoch.current++
    stopSpeaking()
    props.setSingle(false)
    setVoiceActive(false)
  }
  function toggleWake() {
    oneReplyUntil.current = 0
    epoch.current++
    if (record.current?.state === 'recording') record.current.stop()
    wakeMode.current = !wake
    setWake(!wake)
  }
  async function respond(text: string, aloud: boolean) {
    const turn = epoch.current
    const now = last.current
    if (now.busy || now.paused || discard.current || !text.trim()) return
    setHint(false)
    setAnswered(true)
    await now.send(text.trim(), {
      speech_mode: now.practice ? '英语陪练' : now.cfg.speech_mode === '中文' ? '中文' : '日常双语',
      practice_scene: now.practice && now.scene ? now.index : undefined,
      canPlay: () =>
        (aloud || now.cfg.speak) && !discard.current && !last.current.paused && turn === epoch.current,
    })
  }
  function finishSingle() {
    if (record.current?.state === 'recording') record.current.stop()
    else close()
  }
  useEffect(() => {
    if (!started) return
    let live = true,
      frame = 0,
      audio: AudioContext | undefined,
      stream: MediaStream | undefined,
      wait = 0
    const token = new AbortController()
    let transcribing = false
    async function upload(blob: Blob, called: boolean) {
      if (!live || discard.current) return
      if (blob.size < 500) {
        if (props.single) {
          notify('没有听清，请再试一次。')
          close()
        }
        return
      }
      const turn = epoch.current
      transcribing = true
      setStage('正在本机转写')
      const form = new FormData()
      form.append('language', last.current.language)
      form.append('file', blob, 'pilo-recording.webm')
      try {
        const result = await post<{ text: string }>('/transcribe', form, token.signal)
        if (!live || discard.current || turn !== epoch.current || last.current.paused) return
        let t = result.text.trim()
        if (!t || /^(谢谢观看|感谢观看|请不吝点赞|字幕|字幕由|MING PAO)/i.test(t)) {
          if (props.single) notify('没有听清，请再说一次。')
          return
        }
        if (props.single) {
          last.current.insert(t)
          return
        }
        if (wakeMode.current) {
          const word = last.current.cfg.wake
          const rest = afterWake(t, word)
          if (rest === null && !called) {
            setSpeech('没有听到唤醒词')
            return
          }
          t = rest ?? t
          if (!t) {
            setSpeech('我在，接着说吧。')
            oneReplyUntil.current = Date.now() + 12000
            return
          }
        }
        setSpeech(t)
        setStage('正在回应')
        await respond(t, true)
      } catch (e) {
        if (live && !token.signal.aborted && turn === epoch.current) {
          notify(errorText(e))
          if (!props.single) setPaused(true)
        }
      } finally {
        transcribing = false
        if (props.single && live) close()
      }
    }
    function capture() {
      if (!stream || !live || running.current) return
      const supported = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'].find((m) =>
        MediaRecorder.isTypeSupported(m),
      )
      const recorder = new MediaRecorder(stream, supported ? { mimeType: supported } : undefined)
      const captureEpoch = epoch.current
      const called = Date.now() < oneReplyUntil.current
      oneReplyUntil.current = 0
      const chunks: Blob[] = []
      record.current = recorder
      running.current = true
      recorder.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data)
      }
      recorder.onstop = () => {
        running.current = false
        record.current = null
        if (live && !discard.current && !last.current.paused && captureEpoch === epoch.current)
          upload(new Blob(chunks, { type: recorder.mimeType }), called)
      }
      recorder.start(300)
    }
    async function init() {
      if (!navigator.mediaDevices?.getUserMedia || !('MediaRecorder' in window))
        throw new Error('当前浏览器不支持录音，请使用 Mac 上的 Safari 或 Chrome。')
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        video: false,
      })
      if (!live) {
        stream.getTracks().forEach((t) => t.stop())
        return
      }
      audio = new AudioContext()
      await audio.resume()
      const source = audio.createMediaStreamSource(stream),
        analyser = audio.createAnalyser()
      analyser.fftSize = 1024
      source.connect(analyser)
      const data = new Float32Array(analyser.fftSize)
      let start = 0,
        voiced = 0,
        lastShown = 0,
        wasSpeaking = false
      const cycle = (time: number) => {
        if (!live) return
        frame = requestAnimationFrame(cycle)
        if (time - lastShown < 42) return
        lastShown = time
        if (last.current.paused) {
          if (record.current?.state === 'recording') record.current.stop()
          stream?.getAudioTracks().forEach((t) => {
            t.enabled = false
          })
          setStage('已暂停')
          setLevel(0)
          return
        }
        stream?.getAudioTracks().forEach((t) => {
          t.enabled = true
        })
        if (transcribing) return
        analyser.getFloatTimeDomainData(data)
        let energy = 0
        for (const x of data) energy += x * x
        const rms = Math.sqrt(energy / data.length)
        setLevel(Math.min(1, rms * 14))
        const playing = isSpeaking()
        if (last.current.busy || playing) {
          if (record.current?.state === 'recording') {
            epoch.current++
            record.current.stop()
          }
          setStage(playing ? '正在朗读' : '正在想')
          wasSpeaking = true
          if (rms > 0.104 && playing) {
            wait += 1
            if (wait >= 5) {
              stopSpeaking()
              wait = 0
              wasSpeaking = false
              start = time
              voiced = time
              capture()
            }
          } else wait = 0
          return
        }
        if (wasSpeaking) {
          wasSpeaking = false
          wait = 0
          voiced = 0
          start = 0
        }
        if (!running.current && record.current === null) {
          if (props.single || rms > 0.017) {
            capture()
            start = time
            voiced = time
          } else {
            setStage(
              wakeMode.current && Date.now() >= oneReplyUntil.current
                ? '等待「' + last.current.cfg.wake + '」'
                : '我在听',
            )
            return
          }
        }
        if (record.current?.state !== 'recording') return
        if (rms > 0.014) voiced = time
        setStage(props.single ? '听写中' : '我在听')
        if (
          time - start > 115000 ||
          (!props.single && time - voiced > (last.current.practice ? 1750 : 1150) && time - start > 1350)
        ) {
          record.current.stop()
        }
      }
      frame = requestAnimationFrame(cycle)
    }
    init().catch((e) => {
      if (live) {
        notify(e.name === 'NotAllowedError' ? '没有麦克风权限，请在浏览器中允许录音。' : errorText(e))
        close()
      }
    })
    return () => {
      live = false
      token.abort()
      cancelAnimationFrame(frame)
      if (record.current?.state === 'recording') record.current.stop()
      stream?.getTracks().forEach((t) => t.stop())
      audio?.close().catch(() => {})
      running.current = false
    }
  }, [started])
  const showPractice = practice && !props.single && !!scene
  const preview = reading?.id === 'scene' || reading?.id === 'example'
  return (
    <div className={'voice-panel ' + (props.single ? 'dictating' : 'talking')}>
      <div className="voice-state">
        <Pilo avatar={lookFor(cfg.avatar, cfg.ink_pose, paused ? '' : busy ? '阅读' : '倾听')} small />
        <div>
          <strong role="status">{started ? stage : practice ? '英语陪练' : '语音对话'}</strong>
          <p>
            {!started
              ? practice
                ? answered
                  ? '可以接着聊，也可以换个场景。'
                  : '先听一句，再试着接话。说中文也可以。'
                : '点开始后才会收音，停顿时自动发送。'
              : props.single
                ? '结束后先检查文字，再发送。'
                : paused
                  ? '麦克风已静音。'
                  : speech || '停顿后发送，可随时打断。'}
          </p>
        </div>
        {!started && (
          <button
            className="practice-toggle"
            aria-pressed={practice}
            disabled={busy}
            onClick={() => {
              stopSpeaking()
              setPractice(!practice)
              setAnswered(false)
              setHint(false)
            }}
          >
            <Languages />
            {practice ? '日常聊天' : '练英语'}
          </button>
        )}
        {started && (
          <div className="sound-level" aria-hidden="true">
            {[0.35, 0.8, 0.52, 1, 0.65, 0.4].map((a, i) => (
              <i key={i} style={{ height: 4 + level * 26 * a + 'px' }} />
            ))}
          </div>
        )}
        <IconButton
          label={props.single ? '取消听写' : '结束语音对话'}
          icon={started && !props.single ? PhoneOff : X}
          onClick={close}
        />
      </div>
      {showPractice && answered && (
        <div className="practice-label practice-again">
          <span>{scene.topic}</span>
          <button
            className="change-scene"
            disabled={busy || !!typed.trim()}
            onClick={() => {
              stopSpeaking()
              epoch.current++
              if (record.current?.state === 'recording') record.current.stop()
              setChoice(choice + 1)
              setHint(false)
              setAnswered(false)
              setSpeech('')
            }}
          >
            <RotateCw />
            换个场景
          </button>
        </div>
      )}
      {showPractice && !answered && (
        <div className="practice" aria-label="日常英语场景">
          <div className="practice-label">
            <span>{scene.topic}</span>
            <button
              disabled={busy}
              className="change-scene"
              onClick={() => {
                stopSpeaking()
                setChoice(choice + 1)
                setHint(false)
              }}
            >
              <RotateCw />
              换一句
            </button>
          </div>
          <div className="practice-line">
            <strong lang="en">{scene.line}</strong>
            <IconButton
              label={reading?.id === 'scene' ? '停止示范' : '慢速听示范'}
              icon={reading?.id === 'scene' ? Square : Volume2}
              onClick={() => say({ id: 'scene', text: scene.line, cfg, slower: true, notify })}
            />
          </div>
          <button
            className="practice-hint"
            aria-expanded={hint}
            onClick={() => {
              setHint(!hint)
              stopSpeaking('example')
            }}
          >
            {hint ? '收起提示' : '看中文和示范回答'}
            <ChevronDown />
          </button>
          {hint && (
            <div className="practice-example">
              <p>{scene.meaning}</p>
              <button
                onClick={() => say({ id: 'example', text: scene.example, cfg, slower: true, notify })}
              >
                <span lang="en">{scene.example}</span>
                {reading?.id === 'example' ? (
                  <Square aria-label="停止示范回答" />
                ) : (
                  <Volume2 aria-label="慢速听示范回答" />
                )}
              </button>
            </div>
          )}
        </div>
      )}
      {practice && !started && (
        <form
          className="practice-type"
          onSubmit={(e) => {
            e.preventDefault()
            if (!typed.trim() || busy) return
            void respond(typed, false)
            setTyped('')
          }}
        >
          <input
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            maxLength={2000}
            aria-label="打字练习"
            placeholder="也可以打字回答…"
          />
          <IconButton type="submit" icon={ArrowUp} label="发送练习回答" disabled={busy || !typed.trim()} />
        </form>
      )}
      <div className="actions">
        <label className="listen-language">
          <select aria-label="听写语言" value={language} onChange={(e) => setLanguage(e.target.value)}>
            <option value="auto">中英自动</option>
            <option value="zh">普通话</option>
            <option value="en">英语</option>
          </select>
          <ChevronDown />
        </label>
        {props.single ? (
          <button className="small-primary" onClick={finishSingle} disabled={stage !== '听写中'}>
            <Check />
            完成听写
          </button>
        ) : (
          <>
            <button
              aria-pressed={wake}
              className={'ghost ' + (wake ? 'accent' : '')}
              onClick={toggleWake}
              title={wake ? '等待唤醒词「' + cfg.wake + '」' : '仅在叫我时回应'}
            >
              <Radio />
              {wake ? '已开启唤醒词' : '仅在叫我时回应'}
            </button>
            <div className="stretch" />
            {started ? (
              <>
                {(busy || (reading && !preview)) && (
                  <button className="secondary" onClick={props.stop}>
                    打断
                  </button>
                )}
                <button
                  className="secondary"
                  onClick={() => {
                    epoch.current++
                    oneReplyUntil.current = 0
                    stopSpeaking()
                    setPaused(!paused)
                  }}
                >
                  {paused ? <Mic /> : <MicOff />}
                  {paused ? '继续' : '暂停'}
                </button>
              </>
            ) : (
              <button
                className="small-primary"
                disabled={busy || info?.asr === false}
                onClick={() => {
                  stopSpeaking()
                  start(true)
                }}
              >
                <Mic />
                开始说话
              </button>
            )}
          </>
        )}
      </div>
      {!props.single && !started && info?.asr === false && (
        <p className="voice-unavailable">本机还没有听写组件，可以先试听或打字练习。</p>
      )}
    </div>
  )
}
