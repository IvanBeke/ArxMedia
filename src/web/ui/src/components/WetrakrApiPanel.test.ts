import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ImportModeSelector from '@/components/ImportModeSelector.vue'
import WetrakrApiPanel from '@/components/WetrakrApiPanel.vue'
import type { WetrakrStatus } from '@/types/api'

const api = vi.hoisted(() => ({
  getWetrakrStatus: vi.fn(),
  authorizeWetrakr: vi.fn(),
  confirmWetrakr: vi.fn(),
  syncWetrakr: vi.fn(),
  updateWetrakrSettings: vi.fn(),
  disconnectWetrakr: vi.fn(),
}))

vi.mock('@/api', () => ({ trackingAPI: api }))

const schedule = { id: 1, run_at: '06:00', import_mode: 'new_items', next_run_at: null, last_run_at: null, last_error: '' } as const

function connected(overrides: Partial<NonNullable<WetrakrStatus['connection']>> = {}): WetrakrStatus {
  return { configured: true, connection: { pending: false, needs_reconnect: false, schedules: [{ ...schedule }], ...overrides } }
}

async function mountPanel(status: WetrakrStatus) {
  api.getWetrakrStatus.mockResolvedValue(status)
  const wrapper = mount(WetrakrApiPanel)
  await flushPromises()
  return wrapper
}

type Panel = Awaited<ReturnType<typeof mountPanel>>

function button(wrapper: Panel, text: string) {
  const found = wrapper.findAll('button').find((item) => item.text() === text)
  if (!found) throw new Error(`No "${text}" button`)
  return found
}

describe('WetrakrApiPanel', () => {
  beforeEach(() => {
    Object.values(api).forEach((mock) => mock.mockReset())
  })

  it('offers to connect when there is no connection', async () => {
    const wrapper = await mountPanel({ configured: true, connection: null })

    expect(button(wrapper, 'Connect WeTrakr').exists()).toBe(true)
  })

  it('offers all three import modes and confirms the chosen setup', async () => {
    api.confirmWetrakr.mockResolvedValue({ id: 7 })
    const wrapper = await mountPanel(connected({ pending: true, schedules: [] }))

    const modes = wrapper.getComponent(ImportModeSelector).findAll('[role="radio"]')
    expect(modes).toHaveLength(3)
    await modes[2]!.trigger('click')
    await button(wrapper, 'Import').trigger('click')
    await flushPromises()

    expect(api.confirmWetrakr).toHaveBeenCalledWith({ frequency: 'once', run_at: '03:00', import_mode: 'mirror_imported_set' })
    expect(wrapper.emitted('started')).toEqual([[{ id: 7 }]])
  })

  it('syncs now with the chosen mode', async () => {
    api.syncWetrakr.mockResolvedValue({ id: 8 })
    const wrapper = await mountPanel(connected())

    await button(wrapper, 'Sync now').trigger('click')
    await button(wrapper, 'Import').trigger('click')
    await flushPromises()

    expect(api.syncWetrakr).toHaveBeenCalledWith('update_existing')
  })

  it('saves added times and blocks duplicates', async () => {
    const wrapper = await mountPanel(connected())
    await button(wrapper, 'Settings').trigger('click')
    expect(wrapper.get('button[aria-label="Remove time"]').attributes('disabled')).toBeDefined()

    await button(wrapper, 'Add time').trigger('click')
    const added = wrapper.findAll('input[type="time"]')[1]!
    await added.setValue('06:00')
    expect(button(wrapper, 'Save').attributes('disabled')).toBeDefined()

    await added.setValue('22:00')
    await button(wrapper, 'Save').trigger('click')
    await flushPromises()

    expect(api.updateWetrakrSettings).toHaveBeenCalledWith({
      schedules: [
        { id: 1, run_at: '06:00', import_mode: 'new_items' },
        { run_at: '22:00', import_mode: 'update_existing' },
      ],
    })
  })

  it('offers only reconnect and disconnect once access expired', async () => {
    const wrapper = await mountPanel(connected({ needs_reconnect: true }))

    expect(wrapper.findAll('button').map((item) => item.text())).toEqual(['Connect WeTrakr', 'Disconnect'])
  })
})
