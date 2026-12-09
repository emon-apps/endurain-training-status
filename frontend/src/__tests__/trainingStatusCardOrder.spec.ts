import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import { clearUserScopedStorage } from '@/lib/storage'
import { useCardOrderStore } from '@/features/trainingStatus/stores/cardOrder'
import { arrange, isOrigin, move } from '@/features/trainingStatus/utils/cardOrder'

const ORIGIN = ['a', 'b', 'c', 'd']
const STORED = 'endurain:trainingStatusCardOrder'

describe('arranging the cards of a screen', () => {
  it('lays them out in the origin order when none is kept', () => {
    expect(arrange(null, ORIGIN)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('follows a full kept order', () => {
    expect(arrange(['d', 'b', 'a', 'c'], ORIGIN)).toEqual(['d', 'b', 'a', 'c'])
  })

  it('drops a kept key whose block is gone', () => {
    expect(arrange(['d', 'gone', 'b', 'a', 'c'], ORIGIN)).toEqual(['d', 'b', 'a', 'c'])
  })

  it('puts a new key first when no key before it in the origin is placed', () => {
    expect(arrange(['d', 'c', 'b'], ORIGIN)).toEqual(['a', 'd', 'c', 'b'])
  })

  it('puts a new key right after the key before it in the origin', () => {
    expect(arrange(['d', 'a', 'c'], ORIGIN)).toEqual(['d', 'a', 'b', 'c'])
  })

  it('puts a new key last when the key before it is last', () => {
    expect(arrange(['b', 'a', 'c'], ORIGIN)).toEqual(['b', 'a', 'c', 'd'])
  })

  it('keeps two new keys that follow each other in their origin order', () => {
    expect(arrange(['d', 'a'], ORIGIN)).toEqual(['d', 'a', 'b', 'c'])
    expect(arrange(['d', 'c'], ORIGIN)).toEqual(['a', 'b', 'd', 'c'])
  })

  it('lays them out in the origin order from an empty kept order', () => {
    expect(arrange([], ORIGIN)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('keeps a key held twice at its first place only', () => {
    expect(arrange(['d', 'b', 'd', 'a', 'b', 'c'], ORIGIN)).toEqual(['d', 'b', 'a', 'c'])
  })
})

describe('moving a card', () => {
  it('moves it up before another', () => {
    expect(move(ORIGIN, 'c', 'a')).toEqual(['c', 'a', 'b', 'd'])
  })

  it('moves it down before another', () => {
    expect(move(ORIGIN, 'a', 'd')).toEqual(['b', 'c', 'a', 'd'])
  })

  it('moves it last when dropped before nothing', () => {
    expect(move(ORIGIN, 'b', null)).toEqual(['a', 'c', 'd', 'b'])
  })

  it('leaves the order alone when dropped where it was', () => {
    expect(move(ORIGIN, 'b', 'c')).toEqual(['a', 'b', 'c', 'd'])
    expect(move(ORIGIN, 'b', 'b')).toEqual(['a', 'b', 'c', 'd'])
  })

  it('leaves the order alone when the card dropped is not in it', () => {
    expect(move(ORIGIN, 'gone', 'a')).toEqual(['a', 'b', 'c', 'd'])
    expect(move(ORIGIN, 'gone', null)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('moves it last when dropped before a card not in the order', () => {
    expect(move(ORIGIN, 'a', 'gone')).toEqual(['b', 'c', 'd', 'a'])
  })

  it('keeps the rank of absent blocks between the shown ones', () => {
    // 'x' and 'y' are not on the screen right now.
    expect(move(['a', 'x', 'b', 'y', 'c'], 'c', 'b')).toEqual(['a', 'x', 'c', 'b', 'y'])
    expect(move(['a', 'x', 'b', 'y', 'c'], 'a', null)).toEqual(['x', 'b', 'y', 'c', 'a'])
  })
})

describe('telling the origin order', () => {
  it('is the same keys in the same order', () => {
    expect(isOrigin(['a', 'b', 'c', 'd'], ORIGIN)).toBe(true)
    expect(isOrigin(['a', 'c', 'b', 'd'], ORIGIN)).toBe(false)
    expect(isOrigin(['a', 'b', 'c'], ORIGIN)).toBe(false)
    expect(isOrigin(['a', 'b', 'c', 'd', 'e'], ORIGIN)).toBe(false)
  })
})

describe('the card order kept on the device', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('reads an unreadable or misshapen value as nothing kept', () => {
    for (const raw of ['{not json', '["today"]', '{"overview":[1,2]}', 'null', '"x"']) {
      localStorage.setItem(STORED, raw)
      setActivePinia(createPinia())
      const store = useCardOrderStore()
      expect(store.orderOf('overview')).toEqual([
        'today',
        'hrMax',
        'intensity',
        'predictions',
        'loadChart',
      ])
      expect(store.arranged).toBe(false)
    }
  })

  it('ignores a whole value one screen of which is damaged', () => {
    localStorage.setItem(STORED, '{"week":["load","figures","review","days"],"load":["recent",2]}')
    const store = useCardOrderStore()
    expect(store.arranged).toBe(false)
    expect(store.orderOf('week')).toEqual(['figures', 'review', 'days', 'load'])
    expect(store.orderOf('load')).toEqual(['tiles', 'spikes', 'chart', 'intensity', 'recent'])
    expect(localStorage.getItem(STORED)).toBe(
      '{"week":["load","figures","review","days"],"load":["recent",2]}',
    )
  })

  it('reads the known screens of a value that names an unknown one, and writes it back without it', () => {
    localStorage.setItem(STORED, '{"gone":["x","y"],"week":["load","figures","review","days"]}')
    const store = useCardOrderStore()
    expect(store.arranged).toBe(true)
    expect(store.orderOf('week')).toEqual(['load', 'figures', 'review', 'days'])
    expect(JSON.parse(localStorage.getItem(STORED) ?? 'null')).toEqual({
      week: ['load', 'figures', 'review', 'days'],
    })
  })

  it('forgets on reading a screen kept in the origin order, and writes the value back without it', () => {
    localStorage.setItem(
      STORED,
      '{"week":["figures","review","days","load"],"load":["recent","tiles","spikes","chart","intensity"]}',
    )
    const store = useCardOrderStore()
    expect(store.arranged).toBe(true)
    expect(JSON.parse(localStorage.getItem(STORED) ?? 'null')).toEqual({
      load: ['recent', 'tiles', 'spikes', 'chart', 'intensity'],
    })
  })

  it('forgets on reading an empty order, or one that is the origin once a gone block is left out', () => {
    for (const raw of [
      '{"week":[]}',
      '{"week":["figures","gone","review","days","load"]}',
      '{"week":["figures","review","days"]}',
      '{"week":["figures","figures","review","days","load"]}',
    ]) {
      localStorage.setItem(STORED, raw)
      setActivePinia(createPinia())
      expect(useCardOrderStore().arranged).toBe(false)
      expect(localStorage.getItem(STORED)).toBeNull()
    }
  })

  it('keeps a moved order, and forgets the screen once it is back to the origin', () => {
    const store = useCardOrderStore()
    store.drop('week', 'load', 'figures')
    expect(store.orderOf('week')).toEqual(['load', 'figures', 'review', 'days'])
    expect(JSON.parse(localStorage.getItem(STORED) ?? 'null')).toEqual({
      week: ['load', 'figures', 'review', 'days'],
    })
    expect(store.arranged).toBe(true)

    store.drop('fitness', 'index', 'thresholds')
    store.drop('week', 'load', null)
    expect(JSON.parse(localStorage.getItem(STORED) ?? 'null')).toEqual({
      fitness: ['index', 'thresholds', 'thresholdsChart', 'recovery'],
    })

    store.drop('fitness', 'index', 'recovery')
    expect(localStorage.getItem(STORED)).toBeNull()
    expect(store.arranged).toBe(false)
  })

  it('removes the stored key on reset', () => {
    const store = useCardOrderStore()
    store.drop('load', 'recent', 'tiles')
    store.drop('predictions', 'goal', null)
    expect(localStorage.getItem(STORED)).not.toBeNull()
    store.reset()
    expect(localStorage.getItem(STORED)).toBeNull()
    expect(store.arranged).toBe(false)
    expect(store.orderOf('load')).toEqual(['tiles', 'spikes', 'chart', 'intensity', 'recent'])
  })

  it('still reads the kept order after the user-scoped storage is cleared', () => {
    useCardOrderStore().drop('overview', 'loadChart', 'today')
    clearUserScopedStorage()
    setActivePinia(createPinia())
    const store = useCardOrderStore()
    expect(store.orderOf('overview')).toEqual([
      'loadChart',
      'today',
      'hrMax',
      'intensity',
      'predictions',
    ])
    expect(store.arranged).toBe(true)
  })
})
