// A deliberately small Markdown reader for the assistant's answers: headings,
// bullet and numbered lists, tables, notes, and inline **bold**, *italic*,
// `code` and asset ids. It produces plain data, never HTML, so nothing the
// model writes is executed.

export type Inline =
  | { kind: 'text'; text: string; bold?: boolean; italic?: boolean }
  | { kind: 'code'; text: string }
  | { kind: 'asset'; text: string }

export type Block =
  | { kind: 'paragraph'; lines: Inline[][] }
  | { kind: 'heading'; level: number; content: Inline[] }
  | { kind: 'list'; ordered: boolean; items: Inline[][] }
  | { kind: 'table'; head: Inline[][]; rows: Inline[][][] }
  | { kind: 'rule' }

const ASSET = /^PIMS-[A-Z0-9]{2,8}-\d{4}-\d{6}$/
// Longest markers first, so ***x*** is not read as ** + *x* + **.
const INLINE =
  /(`[^`\n]+`|\*\*\*[^*\n]+\*\*\*|\*\*(?:[^*\n]|\*(?!\*))+\*\*|(?<![\w*])\*(?![\s*])[^*\n]+(?<!\s)\*(?![\w*])|(?<![\w_])_(?!\s)[^_\n]+(?<!\s)_(?![\w_])|\bPIMS-[A-Z0-9]{2,8}-\d{4}-\d{6}\b)/g

type Style = { bold?: boolean; italic?: boolean }

function styled(text: string, style: Style): Inline[] {
  // Marks may be nested (**bold with *italic* inside**) and may wrap an asset id.
  return parseInline(text).map((part) =>
    part.kind === 'text' ? { ...part, ...style, ...pick(part) } : part,
  )
}

const pick = (part: Style): Style => ({
  ...(part.bold ? { bold: true } : {}),
  ...(part.italic ? { italic: true } : {}),
})

export function parseInline(text: string): Inline[] {
  return text
    .split(INLINE)
    .filter((part) => part !== '')
    .flatMap((part): Inline[] => {
      if (part.length > 2 && part.startsWith('`') && part.endsWith('`')) {
        const code = part.slice(1, -1)
        return [ASSET.test(code) ? { kind: 'asset', text: code } : { kind: 'code', text: code }]
      }
      if (part.length > 6 && part.startsWith('***') && part.endsWith('***')) {
        return styled(part.slice(3, -3), { bold: true, italic: true })
      }
      if (part.length > 4 && part.startsWith('**') && part.endsWith('**')) {
        return styled(part.slice(2, -2), { bold: true })
      }
      if (part.length > 2 && /^([*_]).+\1$/.test(part)) {
        return styled(part.slice(1, -1), { italic: true })
      }
      if (ASSET.test(part)) return [{ kind: 'asset', text: part }]
      return [{ kind: 'text', text: part }]
    })
}

/** The cell's words, for deciding how to align it. */
export const plainText = (parts: Inline[]) => parts.map((part) => part.text).join('')

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, '')
    .split('|')
    .map((cell) => parseInline(cell.trim()))

const isDivider = (line: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line)
const BULLET = /^\s*([-*•]|\d+[.)])\s+(.*)$/
const HEADING = /^(#{1,6})\s+(.*?)\s*#*$/
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/

export function parseMarkdown(source: string): Block[] {
  const lines = source.replace(/\r/g, '').split('\n')
  const blocks: Block[] = []
  let index = 0
  while (index < lines.length) {
    const line = lines[index]
    if (line.trim() === '') {
      index += 1
      continue
    }
    if (RULE.test(line)) {
      blocks.push({ kind: 'rule' })
      index += 1
      continue
    }
    const heading = HEADING.exec(line)
    if (heading) {
      blocks.push({ kind: 'heading', level: heading[1].length, content: parseInline(heading[2]) })
      index += 1
      continue
    }
    if (line.includes('|') && index + 1 < lines.length && isDivider(lines[index + 1])) {
      const head = cells(line)
      const rows: Inline[][][] = []
      index += 2
      while (index < lines.length && lines[index].includes('|') && lines[index].trim() !== '') {
        // Every row gets exactly the header's number of cells, so columns line up.
        const row = cells(lines[index]).slice(0, head.length)
        while (row.length < head.length) row.push([])
        rows.push(row)
        index += 1
      }
      blocks.push({ kind: 'table', head, rows })
      continue
    }
    const first = BULLET.exec(line)
    if (first) {
      const ordered = /\d/.test(first[1])
      const items: Inline[][] = []
      while (index < lines.length) {
        const match = BULLET.exec(lines[index])
        if (!match || /\d/.test(match[1]) !== ordered) break
        items.push(parseInline(match[2]))
        index += 1
        // A wrapped or indented continuation line belongs to the same item.
        while (
          index < lines.length &&
          /^\s{2,}\S/.test(lines[index]) &&
          !BULLET.test(lines[index])
        ) {
          items[items.length - 1].push({ kind: 'text', text: ' ' }, ...parseInline(lines[index].trim()))
          index += 1
        }
      }
      blocks.push({ kind: 'list', ordered, items })
      continue
    }
    const paragraph: Inline[][] = []
    while (
      index < lines.length &&
      lines[index].trim() !== '' &&
      !BULLET.test(lines[index]) &&
      !HEADING.test(lines[index]) &&
      !(lines[index].includes('|') && index + 1 < lines.length && isDivider(lines[index + 1]))
    ) {
      paragraph.push(parseInline(lines[index].replace(/^>\s?/, '')))
      index += 1
    }
    blocks.push({ kind: 'paragraph', lines: paragraph })
  }
  return blocks
}
