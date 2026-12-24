import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import AnimeMangaCard from '@/components/AnimeMangaCard.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { animeMangaEntry } from '@/test-support/animeManga'
import { useAuthStore } from '@/stores/auth'
import type { AniListCard } from '@/types/api'

const api = vi.hoisted(() => ({ setAnimeMangaStatus: vi.fn(), removeAnimeManga: vi.fn() }))

vi.mock('@/api', () => ({ trackingAPI: api, authAPI: {} }))

const card = (overrides: Partial<AniListCard> = {}): AniListCard => ({
  anilist_id: 1, media_type: 'anime', format: 'TV', title: 'Cowboy Bebop', subtitle: '', cover_url: '', ...overrides,
})

function mountCard(item: AniListCard) {
  const pinia = createPinia()
  setActivePinia(pinia)
  vi.spyOn(useAuthStore(), 'isAuthenticated', 'get').mockReturnValue(true)
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:pathMatch(.*)*', component: { template: '<div />' } }] })
  return mount(AnimeMangaCard, { props: { item }, global: { plugins: [pinia, router] } })
}

describe('AnimeMangaCard', () => {
  beforeEach(() => {
    api.setAnimeMangaStatus.mockReset().mockResolvedValue(animeMangaEntry({ status: 'planning', score: null }))
    api.removeAnimeManga.mockReset().mockResolvedValue(undefined)
  })

  it('shows the type and ratings, and adds the title as planned', async () => {
    const item = card({ mean_score: 86 })
    const wrapper = mountCard(item)

    expect(wrapper.text()).toContain('Anime')
    expect(wrapper.text()).toContain('8.6')
    await wrapper.get('button[aria-label=\'Add as "Plan to watch"\']').trigger('click')
    await flushPromises()

    expect(api.setAnimeMangaStatus).toHaveBeenCalledWith(1, 'planning')
    expect(item.user_status).toBe('planning')
  })

  it('removes a started title only after confirmation', async () => {
    const item = card({ user_status: 'current', user_score: 7 })
    const wrapper = mountCard(item)

    await wrapper.get('button[aria-label="Remove"]').trigger('click')
    expect(api.removeAnimeManga).not.toHaveBeenCalled()
    wrapper.getComponent(ConfirmDialog).vm.$emit('confirm')
    await flushPromises()

    expect(api.removeAnimeManga).toHaveBeenCalledWith(1)
    expect(item.user_status).toBeNull()
  })

  it('reports a failed change', async () => {
    api.setAnimeMangaStatus.mockRejectedValue({ status: 500 })
    const wrapper = mountCard(card())

    await wrapper.get('[data-testid="complete"]').trigger('click')
    await flushPromises()

    expect(wrapper.emitted('error')).toEqual([['Could not update your library.']])
  })
})
