import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, type LocationQueryRaw } from 'vue-router'
import MyAnimeView from '@/views/MyAnimeView.vue'
import MyMangaView from '@/views/MyMangaView.vue'
import AnimeMangaRow from '@/components/AnimeMangaRow.vue'
import PaginationControls from '@/components/PaginationControls.vue'
import { anilistMedia, animeMangaEntry } from '@/test-support/animeManga'

const { getAnimeManga } = vi.hoisted(() => ({ getAnimeManga: vi.fn() }))

vi.mock('@/api', () => ({ trackingAPI: { getAnimeManga } }))

async function mountView(view: typeof MyAnimeView, query: LocationQueryRaw = {}) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { template: '<div />' } }],
  })
  await router.push({ path: '/list', query })
  await router.isReady()
  const wrapper = mount(view, { global: { plugins: [router] } })
  await flushPromises()
  return { wrapper, router }
}

const paged = (results: unknown[], count = results.length) => ({ count, next: null, previous: null, results })
const lastParams = () => getAnimeManga.mock.calls.at(-1)?.[0]

describe.each([
  ['My Anime', 'anime', MyAnimeView],
  ['My Manga', 'manga', MyMangaView],
] as const)('%s', (title, mediaType, view) => {
  beforeEach(() => {
    getAnimeManga.mockReset().mockResolvedValue(paged([animeMangaEntry({ media: anilistMedia({ media_type: mediaType }) })]))
  })

  it('requests its media type once and shows the count and rows', async () => {
    const { wrapper } = await mountView(view)

    expect(getAnimeManga).toHaveBeenCalledTimes(1)
    expect(lastParams()).toEqual({ media_type: mediaType, page: 1, sort: 'updated', direction: 'desc' })
    expect(wrapper.get('h1').text()).toBe(title)
    expect(wrapper.text()).toContain('1 entries')
    expect(wrapper.findAllComponents(AnimeMangaRow)).toHaveLength(1)
  })

  it('reads filters from the URL and keeps changes there', async () => {
    getAnimeManga.mockResolvedValue(paged([animeMangaEntry()], 45))
    const { wrapper, router } = await mountView(view, { search: 'bebop', status: ['current', 'paused'], sort: 'title', page: '2' })

    expect(lastParams()).toMatchObject({ search: 'bebop', status: ['current', 'paused'], sort: 'title', direction: 'asc', page: 2 })

    await wrapper.get('[data-testid="advanced"]').trigger('click')
    await wrapper.findAll('button').find((item) => item.text() === 'Dropped')!.trigger('click')
    await wrapper.get('[data-testid="apply"]').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.query).toMatchObject({ status: ['current', 'paused', 'dropped'], search: 'bebop' })
    expect(router.currentRoute.value.query.page).toBeUndefined()
    expect(lastParams().page).toBe(1)
  })

  it('keeps the page in the URL', async () => {
    getAnimeManga.mockResolvedValue(paged([animeMangaEntry()], 45))
    const { wrapper, router } = await mountView(view)

    wrapper.getComponent(PaginationControls).vm.$emit('go', 2)
    await flushPromises()

    expect(router.currentRoute.value.query.page).toBe('2')
    expect(lastParams().page).toBe(2)
  })

  it('shows the loading, empty and error states', async () => {
    getAnimeManga.mockReturnValueOnce(new Promise(() => {}))
    const loading = await mountView(view)
    expect(loading.wrapper.find('.skeleton').exists()).toBe(true)

    getAnimeManga.mockResolvedValueOnce(paged([]))
    const empty = await mountView(view)
    expect(empty.wrapper.text()).toContain('No entries to show.')

    getAnimeManga.mockRejectedValueOnce({ status: 500 })
    const failed = await mountView(view)
    expect(failed.wrapper.get('[role="alert"]').text()).toContain('Could not load the list.')
  })
})
