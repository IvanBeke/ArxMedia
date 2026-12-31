import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import UserStatCards from '@/components/UserStatCards.vue'
import { animeMangaStats } from '@/test-support/animeManga'
import { libraryStats, ratingStats, watchCountStats, watchTimeStats } from '@/test-support/stats'

describe('UserStatCards', () => {
  const props = { watchCount: watchCountStats(), watchTime: watchTimeStats(), ratings: ratingStats(), animeManga: animeMangaStats(), library: libraryStats() }

  it('shows every card by default', () => {
    const wrapper = mount(UserStatCards, { props })

    expect(wrapper.findAll('.card p.text-2xl').map((value) => value.text())).toEqual(['12', '3', '40', '2', '2h 30m', '4', '3', '8', '2', '1', '120', '14'])
  })

  it('leaves out the show and watchlist cards without the library', () => {
    const wrapper = mount(UserStatCards, { props: { watchCount: props.watchCount, watchTime: props.watchTime, ratings: props.ratings, animeManga: props.animeManga } })

    expect(wrapper.findAll('.card p.text-xs').map((title) => title.text())).toEqual([
      'Movies Watched', 'Episodes Watched', 'Watch time', 'Avg. Rating',
      'Anime Completed', 'Manga Completed', 'Chapters Read', 'Volumes Read',
    ])
  })

  it('counts repeated titles as completed', () => {
    const { anime, manga } = animeMangaStats()
    const repeating = { anime: { ...anime, statuses: { ...anime.statuses, repeating: 3 } }, manga }
    const wrapper = mount(UserStatCards, { props: { ...props, animeManga: repeating } })

    expect(wrapper.findAll('.card p.text-2xl').at(8)?.text()).toBe('5')
  })

  it('shows a dash without an average rating', () => {
    const wrapper = mount(UserStatCards, { props: { ...props, ratings: ratingStats({ average_rating: null }) } })

    expect(wrapper.findAll('.card p.text-2xl').at(7)?.text()).toBe('–')
  })
})
