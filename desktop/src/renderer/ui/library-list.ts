import { UList as LibraryList } from '@lingyzh/ui'
import type { ComponentOptionsMixin, DefineComponent, HTMLAttributes, PublicProps, SlotsType, VNode } from 'vue'

type ListValue = string | number
type ListChange = { id: unknown; value: boolean; path: unknown[]; event?: Event }

// 0.6.4 exposes UList.$props as never to vue-tsc 3.3.13, even for <UList />.
// This is a narrow consumer declaration for our primitive navigation IDs.
// The runtime component, keyboard handling and selection stay in @lingyzh/ui.
interface ListProps extends Pick<HTMLAttributes, 'class' | 'style' | 'role' | 'aria-label' | 'aria-orientation'> {
    id?: string
    modelValue?: ListValue | ListValue[]
    selected?: ListValue[]
    activated?: ListValue | ListValue[]
    opened?: ListValue[]
    multiple?: boolean
    mandatory?: boolean
    selectable?: boolean
    activatable?: boolean
    disabled?: boolean
    readonly?: boolean
    nav?: boolean
    items?: unknown[]
    activeStrategy?: 'independent' | 'single-independent' | 'leaf' | 'single-leaf'
    openStrategy?: 'multiple' | 'single' | 'list'
    navigationStrategy?: 'focus' | 'track'
    navigationIndex?: number
}

type ListEmits = {
    'update:modelValue': (value: unknown[]) => void
    'update:selected': (value: unknown[]) => void
    'update:activated': (value: unknown[]) => void
    'update:opened': (value: unknown[]) => void
    'update:navigationIndex': (value: number) => void
    'click:select': (value: ListChange) => void
    'click:activate': (value: ListChange) => void
    'click:open': (value: ListChange) => void
}

type ListSlots = SlotsType<{
    default: (scope: { selected: unknown[]; activated: unknown[]; opened: unknown[]; registration: unknown }) => VNode[]
}>

export const UList = LibraryList as unknown as DefineComponent<
    ListProps, {}, {}, {}, {}, ComponentOptionsMixin, ComponentOptionsMixin,
    ListEmits, string, PublicProps, ListProps, {}, ListSlots
>
