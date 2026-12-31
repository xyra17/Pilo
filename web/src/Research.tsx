import { useState } from 'react'
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  ChevronDown,
  ExternalLink,
  FileCode2,
  FolderSearch,
  GitBranch,
  Globe,
  Search,
} from 'lucide-react'
import { usePilo } from './context'
import { Action, Field } from './ui'
import { usePreview } from './MyMac'

export type PublicData = {
  repo?: string
  ref?: string
  files?: string[]
  more?: boolean
  issues?: { id: number; title: string; url: string }[]
  hits?: { url: string; title: string; snippet: string }[]
}
export function Sources({ result: r }: { result: PublicData }) {
  const { show, notify } = usePilo(),
    preview = usePreview()
  const [path, change] = useState(''),
    [query, filter] = useState(''),
    [subject, title] = useState(''),
    [body, draft] = useState('')
  const files = (r.files || []).filter((f) => f.toLowerCase().includes(query.toLowerCase()))
  const current = path || files[0] || ''
  return (
    <>
      {r.repo && (
        <div className="repo-data">
          <a href={'https://github.com/' + r.repo + '/tree/' + r.ref} target="_blank" rel="noreferrer">
            <GitBranch />
            {r.repo} · {r.ref?.slice(0, 8)}
            <ArrowUpRight />
          </a>
          {!!r.files?.length && (
            <details>
              <summary>
                选一个文件继续看　{r.files.length}
                {r.more ? ' +' : ''}
              </summary>
              <div className="source-files">
                <label className="search-box">
                  <Search />
                  <input
                    type="search"
                    placeholder="筛选文件路径"
                    value={query}
                    onChange={(e) => {
                      filter(e.target.value)
                      change('')
                    }}
                  />
                </label>
                <span className="select-wrap">
                  <select value={current} onChange={(e) => change(e.target.value)} aria-label="项目文件">
                    {files.map((v) => (
                      <option value={v} key={v}>
                        {v}
                      </option>
                    ))}
                  </select>
                  <ChevronDown />
                </span>
                <Action
                  className="secondary"
                  disabled={!current}
                  run={() => preview('github', { repo: r.repo, path: current, ref: r.ref })}
                >
                  <FileCode2 />
                  预览文件请求
                </Action>
              </div>
            </details>
          )}
          {!!r.issues?.length && (
            <details>
              <summary>近期公开的 Issue</summary>
              {r.issues.map((i) => (
                <a key={i.id} href={i.url} target="_blank" rel="noreferrer">
                  #{i.id} {i.title}
                  <ArrowUpRight />
                </a>
              ))}
            </details>
          )}
          <details>
            <summary>准备一个新 Issue</summary>
            <div className="source-files">
              <Field label="标题">
                <input value={subject} onChange={(e) => title(e.target.value)} maxLength={180} />
              </Field>
              <Field label="正文">
                <textarea
                  value={body}
                  onChange={(e) => draft(e.target.value)}
                  rows={5}
                  maxLength={10000}
                  placeholder="背景、预期、重现步骤和验收条件"
                />
              </Field>
              <Action
                className="secondary"
                disabled={!subject || !body}
                run={async () => {
                  await navigator.clipboard.writeText(subject + '\n\n' + body)
                  notify('已复制标题和正文，尚未发布')
                }}
              >
                复制 Issue 草稿
              </Action>
              <a target="_blank" rel="noreferrer" href={'https://github.com/' + r.repo + '/issues/new'}>
                去 GitHub 填写与发布
                <ExternalLink />
              </a>
            </div>
          </details>
        </div>
      )}
      {r.hits?.map((item, i) => (
        <div className="search-hit" key={i}>
          <a href={item.url} target="_blank" rel="noreferrer">
            {item.title}
            <ArrowUpRight />
          </a>
          <p>{item.snippet}</p>
          <button
            className="text-btn"
            onClick={() => show({ type: 'action', kind: 'web', data: { url: item.url } })}
          >
            <BookOpen />
            预览网页请求
          </button>
        </div>
      ))}
    </>
  )
}
export default function Research({ available }: { available: boolean }) {
  const { handoff, show } = usePilo()
  const [query, change] = useState(handoff?.section === '搜索' ? handoff.text : ''),
    [repo, type] = useState(handoff?.section === 'GitHub' ? handoff.text : ''),
    [path, choose] = useState('')
  const preview = usePreview()
  return (
    <div className="online">
      <section>
        <div className="section-head">
          <h2>
            <Globe />
            搜索与阅读
          </h2>
          <button className="secondary" onClick={() => show({ type: 'action', kind: 'web' })}>
            <BookOpen />
            阅读指定网页
          </button>
        </div>
        <p className="caption">仅把填写的搜索词交给搜索服务。直接阅读链接时，不使用浏览器的登录状态。</p>
        <div className="tool-search">
          <label className="search-box">
            <Search />
            <input
              type="search"
              value={query}
              maxLength={350}
              onChange={(e) => change(e.target.value)}
              placeholder="想找什么资料？"
            />
          </label>
          {available && (
            <Action disabled={!query.trim()} run={() => preview('search', { query })}>
              预览搜索
            </Action>
          )}
          <a
            className="secondary"
            aria-disabled={!query.trim()}
            href={
              query.trim()
                ? 'https://search.brave.com/search?q=' + encodeURIComponent(query.trim())
                : undefined
            }
            target="_blank"
            rel="noreferrer"
          >
            在浏览器中搜索
            <ExternalLink />
          </a>
        </div>
        {!available && (
          <p className="caption">
            浏览器搜索无需配置。设置 PILO_BRAVE_API_KEY 后可以直接在这里查看搜索摘要。
          </p>
        )}
      </section>
      <section>
        <div className="section-head">
          <h2>
            <GitBranch />
            GitHub 项目
          </h2>
        </div>
        <p className="caption">
          查看公开项目的 README、许可证、目录和近期 Issue。选择源文件后可以请 Pilo 解读代码。
        </p>
        <div className="sheet source-files">
          <Field label="仓库地址">
            <input
              value={repo}
              onChange={(e) => type(e.target.value)}
              placeholder="作者/项目名 或 https://github.com/…"
            />
          </Field>
          <Field label="文件路径（可选）" hint="留空会读取项目概览。如果指定文件，仅读取这一份。">
            <input value={path} onChange={(e) => choose(e.target.value)} placeholder="例如，src/main.ts" />
          </Field>
          <div className="actions">
            <div className="stretch" />
            <Action disabled={!repo.trim()} run={() => preview('github', { repo, path })}>
              <FolderSearch />
              预览请求
              <ArrowRight />
            </Action>
          </div>
        </div>
      </section>
    </div>
  )
}
