import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import AnimeMangaRow from '@/components/AnimeMangaRow.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { anilistMedia, animeMangaEntry } from '@/test-support/animeManga'
import type { AnimeMangaEntry } from '@/types/api'

const api = vi.hoisted(() => ({ setAnimeMangaStatus: vi.fn(), removeAnimeManga: vi.fn() }))

vi.mock('@/api', () => ({ trackingAPI: api }))

function mountRow(entry: AnimeMangaEntry, editable: boolean) {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:pathMatch(.*)*', component: { template: '<div />' } }] })
  return mount(AnimeMangaRow, { props: { entry, editable }, global: { plugins: [router] } })
}

const button = (wrapper: ReturnType<typeof mountRow>, text: string) => wrapper.findAll('button').find((item) => item.text().startsWith(text))!

describe('AnimeMangaRow', () => {
  beforeEach(() => {
    api.setAnimeMangaStatus.mockReset().mockResolvedValue(animeMangaEntry())
    api.removeAnimeManga.mockReset().mockResolvedValue(undefined)
  })

  it('shows titles, status, progress, score, format and the detail link without a menu when read-only', () => {
    const wrapper = mountRow(animeMangaEntry(), false)

    expect(wrapper.text()).toContain('Cowboy Bebop')
    expect(wrapper.text()).toContain('Space Cowboy')
    expect(wrapper.get('[data-testid="status"]').text()).toBe('Watching')
    expect(wrapper.text()).toContain('12/24')
    expect(wrapper.text()).toContain('TV · 2024')
    expect(wrapper.find('a[href="/anime/1"]').exists()).toBe(true)
    expect(wrapper.find('details').exists()).toBe(false)
  })

  it('shows the start and completion dates the entry has', () => {
    const both = mountRow(animeMangaEntry({ started_on: '2026-01-02', completed_on: '2026-03-04' }), false)
    const none = mountRow(animeMangaEntry({ started_on: null, completed_on: null }), false)

    expect(both.get('[data-testid="dates"]').text()).toBe('· Started 02/01/2026 · Completed 04/03/2026')
    expect(none.find('[data-testid="dates"]').exists()).toBe(false)
  })

  it('shows manga volumes and reading statuses', () => {
    const media = anilistMedia({ media_type: 'manga', format: '', chapters: null, volumes: 10 })
    const wrapper = mountRow(animeMangaEntry({ media, progress_volumes: 3 }), false)

    expect(wrapper.text()).toContain('12/?')
    expect(wrapper.text()).toContain('vol 3/10')
    expect(wrapper.get('[data-testid="status"]').text()).toBe('Reading')
    expect(wrapper.text()).toContain('Manga · 2024')
  })

  it('changes the status from the menu', async () => {
    const wrapper = mountRow(animeMangaEntry(), true)

    await button(wrapper, 'Paused').trigger('click')
    await flushPromises()

    expect(api.setAnimeMangaStatus).toHaveBeenCalledWith(1, 'paused')
    expect(wrapper.emitted('changed')).toHaveLength(1)
  })

  it('removes only after confirmation', async () => {
    const wrapper = mountRow(animeMangaEntry(), true)

    await button(wrapper, 'Remove').trigger('click')
    expect(api.removeAnimeManga).not.toHaveBeenCalled()

    wrapper.getComponent(ConfirmDialog).vm.$emit('confirm')
    await flushPromises()

    expect(api.removeAnimeManga).toHaveBeenCalledWith(1)
    expect(wrapper.emitted('changed')).toHaveLength(1)
  })

  it('reports a failed change', async () => {
    api.setAnimeMangaStatus.mockRejectedValue({ status: 500 })
    const wrapper = mountRow(animeMangaEntry(), true)

    await button(wrapper, 'Paused').trigger('click')
    await flushPromises()

    expect(wrapper.emitted('error')).toEqual([['Could not update your library.']])
  })
})
