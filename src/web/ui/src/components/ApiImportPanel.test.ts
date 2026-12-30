import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ImportModeSelector from '@/components/ImportModeSelector.vue'
import ApiImportPanel from '@/components/ApiImportPanel.vue'
import type { ApiImportProvider, ApiImportStatus } from '@/types/api'

const api = vi.hoisted(() => ({
  getWetrakrStatus: vi.fn(),
  authorizeWetrakr: vi.fn(),
  confirmWetrakr: vi.fn(),
  syncWetrakr: vi.fn(),
  updateWetrakrSettings: vi.fn(),
  disconnectWetrakr: vi.fn(),
  getAniListStatus: vi.fn(),
  authorizeAniList: vi.fn(),
  confirmAniList: vi.fn(),
  syncAniList: vi.fn(),
  updateAniListSettings: vi.fn(),
  disconnectAniList: vi.fn(),
}))

vi.mock('@/api', () => ({ trackingAPI: api }))

const schedule = { id: 1, run_at: '06:00', import_mode: 'new_items', next_run_at: null } as const

function connected(overrides: Partial<NonNullable<ApiImportStatus['connection']>> = {}): ApiImportStatus {
  return { configured: true, connection: { pending: false, needs_reconnect: false, schedules: [{ ...schedule }], ...overrides } }
}

describe.each([
  ['wetrakr', 'WeTrakr', 'Wetrakr'],
  ['anilist', 'AniList', 'AniList'],
] as const)('ApiImportPanel (%s)', (provider: ApiImportProvider, name, suffix) => {
  const getStatus = api[`get${suffix}Status`]
  const confirm = api[`confirm${suffix}`]
  const sync = api[`sync${suffix}`]
  const updateSettings = api[`update${suffix}Settings`]

  async function mountPanel(status: ApiImportStatus) {
    getStatus.mockResolvedValue(status)
    const wrapper = mount(ApiImportPanel, { props: { provider } })
    await flushPromises()
    return wrapper
  }

  function button(wrapper: Awaited<ReturnType<typeof mountPanel>>, text: string) {
    const found = wrapper.findAll('button').find((item) => (item.text() || item.attributes('aria-label')) === text)
    if (!found) throw new Error(`No "${text}" button`)
    return found
  }

  beforeEach(() => {
    Object.values(api).forEach((mock) => mock.mockReset())
  })

  it('offers to connect when there is no connection', async () => {
    const wrapper = await mountPanel({ configured: true, connection: null })

    expect(button(wrapper, `Connect ${name}`).exists()).toBe(true)
  })

  it('offers all three import modes and confirms the chosen setup', async () => {
    confirm.mockResolvedValue({ id: 7 })
    const wrapper = await mountPanel(connected({ pending: true, schedules: [] }))

    const modes = wrapper.getComponent(ImportModeSelector).findAll('[role="radio"]')
    expect(modes).toHaveLength(3)
    await modes[2]!.trigger('click')
    await button(wrapper, 'Import').trigger('click')
    await flushPromises()

    expect(confirm).toHaveBeenCalledWith({ frequency: 'once', run_at: '03:00', import_mode: 'mirror_imported_set' })
    expect(wrapper.emitted('started')).toEqual([[{ id: 7 }]])
  })

  it('shows the last error and reads it again when an import finishes', async () => {
    const wrapper = await mountPanel(connected({ last_run: { at: '2026-01-02T03:00:00Z', error: 'Source is down' } }))
    expect(wrapper.text()).toContain('Source is down')

    getStatus.mockResolvedValue(connected({ last_run: { at: '2026-01-02T04:00:00Z', error: '' } }))
    await wrapper.setProps({ finishedJobs: 1 })
    await flushPromises()

    expect(wrapper.text()).not.toContain('Source is down')
    expect(wrapper.emitted('active')).toHaveLength(1)
  })

  it('syncs now with the chosen mode', async () => {
    sync.mockResolvedValue({ id: 8 })
    const wrapper = await mountPanel(connected())

    await button(wrapper, 'Sync now').trigger('click')
    await button(wrapper, 'Import').trigger('click')
    await flushPromises()

    expect(sync).toHaveBeenCalledWith('update_existing')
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

    expect(updateSettings).toHaveBeenCalledWith({
      schedules: [
        { id: 1, run_at: '06:00', import_mode: 'new_items' },
        { run_at: '22:00', import_mode: 'update_existing' },
      ],
    })
  })

  it('offers only reconnect and disconnect once access expired', async () => {
    const wrapper = await mountPanel(connected({ needs_reconnect: true }))

    const labels = wrapper.findAll('button').map((item) => item.text() || item.attributes('aria-label'))
    const info = provider === 'wetrakr' ? ['About the sync modes'] : []
    // The last two belong to the disconnect confirmation, closed until asked for.
    expect(labels).toEqual([`Connect ${name}`, 'Disconnect', ...info, 'Cancel', 'Disconnect'])
  })

  it('links to the provider to revoke access and shows the token expiry only for AniList', async () => {
    const wrapper = await mountPanel(connected({ access_expires_at: '2027-12-01T10:00:00Z' }))
    const isAniList = provider === 'anilist'
    const revokeUrl = isAniList ? 'https://anilist.co/settings/apps' : 'https://wetrakr.com/profile/settings/connectedapps'

    expect(wrapper.text().includes('Access expires on December 1, 2027.')).toBe(isAniList)
    expect(wrapper.get(`a[href="${revokeUrl}"]`).text()).toBe(`Revoke access on ${name}`)
  })
})
