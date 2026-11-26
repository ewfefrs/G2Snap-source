import type { EvenHubEvent } from '@evenrealities/even_hub_sdk'
import type { Gesture } from '../app/state'

// OsEventTypeList values; protobuf omits zero, so `undefined` means 0 (click).
const CLICK = 0
const SCROLL_TOP = 1
const SCROLL_BOTTOM = 2
const DOUBLE = 3
const FOREGROUND_ENTER = 4
const FOREGROUND_EXIT = 5
const ABNORMAL_EXIT = 6
const SYSTEM_EXIT = 7

/** Map a hub event to a touchpad gesture; null for everything else (audio, lifecycle, IMU). */
export function toGesture(e: EvenHubEvent): Gesture | null {
  if (e.listEvent) {
    const t = e.listEvent.eventType ?? CLICK
    if (t === CLICK) return { type: 'tap', index: e.listEvent.currentSelectItemIndex ?? 0 }
    if (t === DOUBLE) return { type: 'double' }
    return null
  }
  if (e.textEvent) {
    const t = e.textEvent.eventType
    if (t === SCROLL_TOP) return { type: 'up' }
    if (t === SCROLL_BOTTOM) return { type: 'down' }
    return null
  }
  if (e.sysEvent) {
    const t = e.sysEvent.eventType ?? CLICK
    if (t === CLICK) return { type: 'tap' }
    if (t === DOUBLE) return { type: 'double' }
  }
  return null
}

export type Lifecycle = 'exit' | 'foreground' | 'background'

export function lifecycle(e: EvenHubEvent): Lifecycle | null {
  const t = e.sysEvent?.eventType
  if (t === ABNORMAL_EXIT || t === SYSTEM_EXIT) return 'exit'
  if (t === FOREGROUND_ENTER) return 'foreground'
  if (t === FOREGROUND_EXIT) return 'background'
  return null
}
