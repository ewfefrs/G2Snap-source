import { describe, it, expect } from 'vitest'
import type { EvenHubEvent } from '@evenrealities/even_hub_sdk'
import { toGesture, lifecycle } from './events'

const ev = (e: unknown) => e as EvenHubEvent

describe('toGesture', () => {
  it('sysEvent without type -> tap', () => {
    expect(toGesture(ev({ sysEvent: {} }))).toEqual({ type: 'tap' })
  })
  it('sysEvent 0 -> tap', () => {
    expect(toGesture(ev({ sysEvent: { eventType: 0 } }))).toEqual({ type: 'tap' })
  })
  it('sysEvent 3 -> double', () => {
    expect(toGesture(ev({ sysEvent: { eventType: 3 } }))).toEqual({ type: 'double' })
  })
  it('listEvent without index -> tap index 0', () => {
    expect(toGesture(ev({ listEvent: {} }))).toEqual({ type: 'tap', index: 0 })
  })
  it('listEvent with index -> tap index', () => {
    expect(toGesture(ev({ listEvent: { currentSelectItemIndex: 2 } }))).toEqual({ type: 'tap', index: 2 })
  })
  it('listEvent double -> double', () => {
    expect(toGesture(ev({ listEvent: { eventType: 3 } }))).toEqual({ type: 'double' })
  })
  it('textEvent 1 -> up, 2 -> down', () => {
    expect(toGesture(ev({ textEvent: { eventType: 1 } }))).toEqual({ type: 'up' })
    expect(toGesture(ev({ textEvent: { eventType: 2 } }))).toEqual({ type: 'down' })
  })
  it('other events -> null', () => {
    expect(toGesture(ev({ sysEvent: { eventType: 4 } }))).toBeNull()
    expect(toGesture(ev({ sysEvent: { eventType: 7 } }))).toBeNull()
    expect(toGesture(ev({ textEvent: {} }))).toBeNull()
    expect(toGesture(ev({ audioEvent: { audioPcm: new Uint8Array(2) } }))).toBeNull()
    expect(toGesture(ev({}))).toBeNull()
  })
})

describe('lifecycle', () => {
  it('maps system exits and foreground events', () => {
    expect(lifecycle(ev({ sysEvent: { eventType: 6 } }))).toBe('exit')
    expect(lifecycle(ev({ sysEvent: { eventType: 7 } }))).toBe('exit')
    expect(lifecycle(ev({ sysEvent: { eventType: 4 } }))).toBe('foreground')
    expect(lifecycle(ev({ sysEvent: { eventType: 5 } }))).toBe('background')
    expect(lifecycle(ev({ sysEvent: {} }))).toBeNull()
    expect(lifecycle(ev({ textEvent: { eventType: 1 } }))).toBeNull()
  })
})
