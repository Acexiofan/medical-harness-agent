import DOMPurify from 'dompurify'
import MarkdownIt from 'markdown-it'

const SECTION_INDEX: Record<string, string> = {
  患者信息: '01',
  指南依据: '02',
  临床诊断建议: '03',
  用药与随访注意: '04',
}

const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: true,
  typographer: false,
})

const defaultHeadingOpen = md.renderer.rules.heading_open
md.renderer.rules.heading_open = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  const inline = tokens[idx + 1]
  if ((token.tag === 'h1' || token.tag === 'h2') && inline?.type === 'inline') {
    const section = Object.entries(SECTION_INDEX).find(([title]) =>
      inline.content.includes(title),
    )
    if (section) {
      // Models occasionally use a level-1 heading for the first section. Normalise
      // the four clinical sections so the review document has one visual rhythm.
      token.tag = 'h2'
      token.attrJoin('class', 'report-heading')
      token.attrSet('data-index', section[1])
    }
  }
  if (token.tag === 'h3') token.attrJoin('class', 'report-subheading')
  if (defaultHeadingOpen) return defaultHeadingOpen(tokens, idx, options, env, self)
  return self.renderToken(tokens, idx, options)
}

md.renderer.rules.table_open = () => '<div class="table-scroll"><table>\n'
md.renderer.rules.table_close = () => '</table></div>\n'

const defaultLinkOpen = md.renderer.rules.link_open
md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  const hrefValue = token.attrGet('href')
  const href = typeof hrefValue === 'string' ? hrefValue : ''
  if (/^https?:\/\//i.test(href)) {
    token.attrSet('target', '_blank')
    token.attrSet('rel', 'noopener noreferrer nofollow')
  }
  if (defaultLinkOpen) return defaultLinkOpen(tokens, idx, options, env, self)
  return self.renderToken(tokens, idx, options)
}

export function renderMarkdown(source: string): string {
  if (!source.trim()) return ''
  const unsafeHtml = md.render(source)
  return DOMPurify.sanitize(unsafeHtml, {
    ADD_ATTR: ['target', 'rel', 'data-index'],
  })
}
