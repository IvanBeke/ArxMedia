import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import RateShowDialog from '@/components/RateShowDialog.vue'

const { getRatings, rate } = vi.hoisted(() => ({ getRatings: vi.fn(), rate: vi.fn() }))

vi.mock('@/api', () => ({ trackingAPI: { getRatings, rate } }))

async function openDialog() {
  const wrapper = mount(RateShowDialog)
  await wrapper.vm.open({ tmdbId: 7, showName: 'Finale Show' })
  await flushPromises()
  return wrapper
}

describe('RateShowDialog', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    getRatings.mockResolvedValue({ results: [] })
    rate.mockResolvedValue({})
  })

  it('opens for the finished show', async () => {
    const wrapper = await openDialog()

    expect(wrapper.get('dialog').attributes('open')).toBeDefined()
    expect(wrapper.text()).toContain('You finished Finale Show!')
    expect(getRatings).toHaveBeenCalledWith({ media_type: 'tv', tmdb_id: 7 })
  })

  it('prefills an existing rating', async () => {
    getRatings.mockResolvedValue({ results: [{ score: 8 }] })

    const wrapper = await openDialog()

    expect(wrapper.get('[role="radio"][aria-checked="true"]').attributes('aria-label')).toBe('Rate 8 out of 10')
  })

  it('rates the show, emits and closes', async () => {
    const wrapper = await openDialog()

    await wrapper.findAll('[role="radio"]')[8]!.trigger('click')
    await flushPromises()

    expect(rate).toHaveBeenCalledWith({ media_type: 'tv', tmdb_id: 7, score: 9 })
    expect(wrapper.emitted('rated')).toEqual([[9]])
    expect(wrapper.get('dialog').attributes('open')).toBeUndefined()
  })

  it('stays open with an error when rating fails', async () => {
    rate.mockRejectedValue({ detail: 'Nope', status: 400 })
    const wrapper = await openDialog()

    await wrapper.findAll('[role="radio"]')[2]!.trigger('click')
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toBe('Nope')
    expect(wrapper.emitted('rated')).toBeUndefined()
    expect(wrapper.get('dialog').attributes('open')).toBeDefined()
  })

  it('skips without rating', async () => {
    const wrapper = await openDialog()

    await wrapper.get('button.btn-ghost').trigger('click')

    expect(rate).not.toHaveBeenCalled()
    expect(wrapper.get('dialog').attributes('open')).toBeUndefined()
  })
})
