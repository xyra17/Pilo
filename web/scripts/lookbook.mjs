// A self-contained preview of the confirmed designs. No connection to Pilo's local API.
import { chromium } from '@playwright/test'
import { strict as assert } from 'node:assert'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = fileURLToPath(new URL('../../', import.meta.url))
const out = join(root, 'artifacts/looks')
const data = JSON.parse(await readFile(join(root, 'web/src/wardrobe.json'), 'utf8'))
const order = [
  '',
  'cafe',
  'cat',
  '',
  'sprout',
  'baker',
  'snow',
  'artist',
  'post',
  'berry',
  'whale',
  'firefly',
  'sleuth',
  'bamboo',
  'photo',
  '',
  '',
  'fox',
  'music',
  'kite',
]
const ids = order.filter(Boolean)
assert.deepEqual(
  [...ids].sort(),
  Object.keys(data)
    .filter((k) => data[k].collection !== '经典')
    .sort(),
)
const entries = await Promise.all(
  ids.map(async (id) => {
    const picture = await readFile(join(root, 'web/public/art/pilo-' + id + '.webp'))
    const sound = await readFile(join(root, 'pilo/voices/lines/' + id + '.wav'))
    return {
      ...data[id],
      num: String(order.indexOf(id) + 1).padStart(2, '0'),
      src: 'data:image/webp;base64,' + picture.toString('base64'),
      sound: 'data:audio/wav;base64,' + sound.toString('base64'),
    }
  }),
)
const page = `<!DOCTYPE html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pilo · 你选的十六个瞬间</title>
<style>
*{box-sizing:border-box}body{margin:0;background:linear-gradient(135deg,#fffafa,#f7f8ff 44%,#eff4fd);color:#2a2943;font:16px/1.5 'PingFang SC',system-ui,sans-serif;-webkit-font-smoothing:antialiased}
main{width:100%;max-width:1230px;padding:36px clamp(16px,3vw,46px) 46px;margin:auto}
header{display:flex;gap:16px;align-items:center;justify-content:space-between;margin:0 0 22px}
h1{font-size:clamp(24px,2.35vw,32px);letter-spacing:-.7px;font-weight:650;line-height:1.3;margin:0}
header p{margin:7px 0 0;color:#656582;font-size:15px}
mark{background:none;color:#7866cf;font:800 27px/1.3 ui-rounded,'SF Pro Rounded',system-ui,sans-serif;letter-spacing:-1.4px}
section{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:15px}
button{cursor:pointer;font:inherit;color:inherit;border:0;background:none;padding:0}
button:focus-visible{outline:3px solid #7767ca;outline-offset:3px}
[data-color=mist]{--art:#e3effe}[data-color=mint]{--art:#e1f4ed}[data-color=rose]{--art:#ffebea}[data-color=honey]{--art:#fff0db}[data-color=dusk]{--art:#ebe5ff}
article{position:relative;isolation:isolate;border-radius:24px;border:1px solid #ddddeaab;box-shadow:0 4px 16px #63518004;background:linear-gradient(155deg,#fff 12%,var(--art));overflow:hidden}
.view{display:flex;flex-direction:column;align-items:center;justify-content:center;width:100%;padding:12px 0;gap:7px}
.view img{width:123%;margin-inline:-11.5%;aspect-ratio:2;object-fit:contain;filter:drop-shadow(0 5px 7px #5035560c);pointer-events:none}
.view:focus-visible{outline-offset:-4px;border-radius:24px}
@media(hover:hover) and (prefers-reduced-motion:no-preference){.view img{transition:transform .28s}.view:hover img{transform:translateY(-2px) scale(1.035)}}
.view span{position:absolute;left:16px;top:13px;font:600 14px ui-rounded,system-ui,sans-serif;color:#7c7a96}
.view b{font-size:16px;font-weight:550}
.listen{width:35px;height:35px;position:absolute;right:8px;bottom:7px;display:grid;place-items:center;border-radius:50%;color:#7064af}
.listen:is(:hover,[aria-pressed=true]){background:white;color:#5b4da7}
svg{width:17px;height:17px;stroke:currentColor;fill:none;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.7}
dialog{position:fixed;inset:0;padding:0;width:min(760px,94vw);max-height:96dvh;overflow:auto;border:0;border-radius:30px;background:white;color:inherit;text-align:center}
dialog::backdrop{background:#18153568;backdrop-filter:blur(10px)}
dialog div{display:flex;align-items:center;flex-direction:column;overflow:hidden;padding:28px 8px;background:linear-gradient(180deg,var(--art),white)}
dialog img{width:135%;max-height:56dvh;object-fit:contain;pointer-events:none}
dialog button{border-radius:24px;min-width:42px;min-height:42px;background:white;position:absolute}
dialog h2{font-size:22px;margin:14px 0 0}dialog p{margin:6px 0 18px;color:#6b6582}#close{right:15px;top:15px;font-size:22px}
#prev,#next{top:42%;left:15px;font-size:24px}#next{left:auto;right:15px}#say{font-size:14px;color:white;background:#6d5ec7;position:static;padding:0 24px}
@media(max-width:860px){section{grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}.view span{font-size:12px;left:10px;top:9px}.view b{font-size:14px}}
@media(max-width:620px){section{grid-template-columns:repeat(2,minmax(0,1fr))}header p{font-size:13px}main{padding-top:22px}mark{display:none}.view b{font-size:13px}.listen{bottom:5px;right:2px;width:31px;height:31px}.listen svg{width:15px}article{border-radius:18px}.view{padding-top:20px}.view img{width:131%}}
@media(max-width:340px){.view b{font-size:12px}.view b{margin-right:10px}.listen{right:0}}
</style>
<main>
<header><div><h1>Pilo 的十六个瞬间</h1><p>点插画看大图，点小喇叭听 Pilo 说一句。</p></div><mark>Pilo</mark></header>
<section></section>
</main>
<dialog><div><button id="close" aria-label="关闭">×</button><button id="prev" aria-label="上一款">‹</button><img alt=""><button id="next" aria-label="下一款">›</button><h2></h2><p></p><button id="say">听 Pilo 说</button></div></dialog>
<script>
const choices=${JSON.stringify(entries)}
const select=(s)=>document.querySelector(s)
const dialog=select('dialog')
const audio=new Audio()
let playing=-1,current=-1
function stop(){
 audio.pause();playing=-1;audio.removeAttribute('src')
 document.querySelectorAll('.listen').forEach(btn=>{btn.setAttribute('aria-pressed','false')})
 select('#say').textContent='听 Pilo 说'
}
audio.addEventListener('ended',stop)
audio.addEventListener('error',stop)
const icon='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 9h4l5-4v14l-5-4H3zM16 8Q20 12 16 16M19 5Q26 12 19 19"/></svg>'
function play(i){
 const same=i===playing;stop();if(same)return
 playing=i;audio.src=choices[i].sound
 document.querySelectorAll('.listen')[i].setAttribute('aria-pressed','true')
 select('#say').textContent='停止'
 audio.play().catch(()=>{if(playing===i)stop()})
}
function view(i){
 stop();current=(i+choices.length)%choices.length
 const c=choices[current]
 select('dialog div').dataset.color=c.wash
 select('dialog img').src=c.src
 select('dialog img').alt=c.name
 select('dialog h2').textContent=c.num+'  '+c.name
 select('dialog p').textContent=c.desc
 if(!dialog.open)dialog.showModal()
}
choices.forEach((c,i)=>{
 const el=document.createElement('article')
 el.dataset.color=c.wash
 el.innerHTML='<button class="view"><span>'+c.num+'</span><img alt=""><b>'+c.name+'</b></button><button class="listen" aria-label="听听'+c.name+'" aria-pressed="false">'+icon+'</button>'
 el.querySelector('img').src=c.src
 el.querySelector('.view').onclick=()=>view(i)
 el.querySelector('.listen').onclick=()=>play(i)
 select('section').appendChild(el)
})
select('#close').onclick=()=>dialog.close()
select('#prev').onclick=()=>view(current-1)
select('#next').onclick=()=>view(current+1)
select('#say').onclick=()=>play(current)
dialog.onclose=stop
dialog.onclick=e=>{if(e.target===dialog)dialog.close()}
dialog.onkeydown=e=>{if(e.key==='ArrowRight')view(current+1);if(e.key==='ArrowLeft')view(current-1)}
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop()})
window.addEventListener('pagehide',stop)
</script>
</html>`
await mkdir(out, { recursive: true })
const html = join(out, 'Pilo-16.html')
await writeFile(html, page)
const browser = await chromium.launch({
  headless: true,
  channel: process.env.PILO_CHROME || 'chrome',
  args: ['--mute-audio'],
})
try {
  const p = await browser.newPage({ viewport: { width: 1230, height: 1030 }, reducedMotion: 'reduce' })
  const errors = []
  p.on('pageerror', (e) => errors.push(e))
  p.on('request', (r) => {
    if (/^https?:/.test(r.url())) errors.push(r.url())
  })
  await p.goto(pathToFileURL(html).href)
  await p.evaluate(() =>
    Promise.all(Array.from(document.querySelectorAll('.view img'), (img) => img.decode())),
  )
  assert.equal(await p.locator('.view').count(), 16)
  await p.locator('main').screenshot({ path: join(out, 'Pilo-16.png'), animations: 'disabled' })
  await p.locator('.view').nth(ids.indexOf('photo')).click()
  assert.equal(await p.locator('dialog h2').innerText(), '15 小摄影师')
  await p.locator('#say').click()
  await p.waitForFunction(() => audio.currentTime > 0, null, { timeout: 3500 })
  await p.keyboard.press('ArrowRight')
  assert.ok(await p.evaluate(() => audio.paused))
  await p.keyboard.press('Escape')
  await p.setViewportSize({ width: 320, height: 664 })
  assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  assert.deepEqual(errors, [])
  console.log('PASS 16 original illustrations, zoom, local character samples, no external requests', html)
} finally {
  await browser.close()
}
