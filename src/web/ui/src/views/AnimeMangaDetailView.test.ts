import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import AnimeMangaDetailView from '@/views/AnimeMangaDetailView.vue'
import { anilistDetail, animeMangaEntry } from '@/test-support/animeManga'

const api = vi.hoisted(() => ({ getAniList: vi.fn(), refreshAniList: vi.fn(), setAnimeMangaStatus: vi.fn() }))

vi.mock('@/api', () => ({ mediaAPI: { getAniList: api.getAniList, refreshAniList: api.refreshAniList }, trackingAPI: { setAnimeMangaStatus: api.setAnimeMangaStatus } }))

async function mountView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/anime/:id', component: AnimeMangaDetailView },
      { path: '/:pathMatch(.*)*', component: { template: '<div />' } },
    ],
  })
  await router.push('/anime/1')
  await router.isReady()
  const wrapper = mount(AnimeMangaDetailView, { global: { plugins: [router] } })
  await flushPromises()
  return wrapper
}

describe('AnimeMangaDetailView', () => {
  beforeEach(() => {
    api.getAniList.mockReset().mockResolvedValue(anilistDetail())
    api.setAnimeMangaStatus.mockReset()
  })

  it('shows the metadata, links, related titles and read-only imported data', async () => {
    const wrapper = await mountView()

    expect(wrapper.get('h1').text()).toBe('Cowboy Bebop')
    expect(wrapper.get('[data-testid="meta"]').text()).toBe('TV · Finished · Spring 2024 · 24 episodes · 24 min')
    expect(wrapper.get('[title="Mean score"]').text()).toBe('8.6/10')
    expect(wrapper.find('a[href="https://anilist.co/anime/1"]').exists()).toBe(true)
    expect(wrapper.find('a[href="https://myanimelist.net/anime/2"]').exists()).toBe(true)
    expect(wrapper.find('a[href="/manga/5"]').exists()).toBe(false)
    const imported = wrapper.get('[data-testid="imported"]')
    expect(imported.text()).toContain('12/24')
    expect(imported.text()).toContain('8/10')
    expect(imported.text()).toContain('January 2, 2026')
    expect(imported.find('input').exists()).toBe(false)
  })

  it('shows characters, staff and extra details', async () => {
    const wrapper = await mountView()

    expect(wrapper.get('[data-testid="staff-highlights"]').text()).toContain('Director: Shinichiro Watanabe')
    expect(wrapper.text()).toContain('Koichi Yamadera')
    expect(wrapper.text()).toContain('Sunrise')
    expect(wrapper.text()).toContain('Light Novel')

    await wrapper.get('#tab-characters').trigger('click')

    expect(wrapper.find('a[href="https://anilist.co/staff/2"]').exists()).toBe(true)
  })

  it('shows the relations with their type in their own tab', async () => {
    const wrapper = await mountView()

    await wrapper.get('#tab-relations').trigger('click')

    expect(wrapper.find('a[href="/manga/5"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('Source · Light Novel')
  })

  it('adds the title to the list and hides the MAL link without a URL', async () => {
    api.getAniList.mockResolvedValue(anilistDetail({ entry: null, mal_url: null }))
    api.setAnimeMangaStatus.mockResolvedValue(animeMangaEntry({ status: 'planning' }))
    const wrapper = await mountView()

    expect(wrapper.text()).not.toContain('MyAnimeList')
    await wrapper.findAll('button').find((item) => item.text() === 'Add to My Anime')!.trigger('click')
    await flushPromises()

    expect(api.setAnimeMangaStatus).toHaveBeenCalledWith(1, 'planning')
    expect(wrapper.get('[role="group"] button').text()).toBe('Plan to watch')
  })

  it('refreshes the metadata from AniList', async () => {
    api.refreshAniList.mockResolvedValue(anilistDetail({ title: 'Updated title' }))
    const wrapper = await mountView()

    await wrapper.get('[data-testid="refresh"]').trigger('click')
    await flushPromises()

    expect(api.refreshAniList).toHaveBeenCalledWith(1)
    expect(wrapper.get('h1').text()).toBe('Updated title')
  })

  it('shows the loading state', async () => {
    api.getAniList.mockReturnValue(new Promise(() => {}))

    const wrapper = await mountView()

    expect(wrapper.find('.skeleton').exists()).toBe(true)
  })

  it.each([
    [{ status: 404 }, 'This title was not found.'],
    [{ status: 503, error_code: 'ANILIST_RATE_LIMITED' }, 'AniList is limiting requests.'],
    [{ status: 502 }, 'Could not load data from AniList.'],
  ])('shows the failure %o', async (error, message) => {
    api.getAniList.mockRejectedValue(error)

    const wrapper = await mountView()

    expect(wrapper.text()).toContain(message)
  })
})
