import { Fragment, type ReactNode } from 'react'

/**
 * A label with its `{name}` places filled in, each value in a <bdi>: names
 * and places typed in English keep their own direction inside an Urdu
 * sentence instead of being scrambled by it (and the other way round).
 */
export function fillIsolated(text: string, values: Record<string, ReactNode>): ReactNode {
  return text.split(/(\{\w+\})/).map((part, index) => {
    const name = /^\{(\w+)\}$/.exec(part)?.[1]
    if (name === undefined || !(name in values)) return <Fragment key={index}>{part}</Fragment>
    return <bdi key={index}>{values[name]}</bdi>
  })
}
