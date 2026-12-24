import { describe, expect, it, beforeEach, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { authAPI, notificationsAPI } from '@/api'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import AppNav from '@/components/AppNav.vue'
import { useAuthStore } from '@/stores/auth'
import { useNotificationsStore } from '@/stores/notifications'
import { usePreferencesStore } from '@/stores/preferences'
import { required } from '@/test-support/assertions'
import type { ComponentPublicInstance } from 'vue'
import type { User } from '@/types/api'

const user: User = { id: 1, username: 'alex', email: '', bio: '', avatar: null, location: '', website: '', preferred_region: '', language: 'en', account_visibility: 'public', followers_count: 0, following_count: 0, is_staff: false, integrations: { radarr: false, sonarr: false, jellyfin: false }, created_at: '' }

function mountAppNav() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { template: '<div />' } }],
  })

  return mount(AppNav, {
    global: {
      plugins: [router],
      stubs: {
        SearchBar: true,
        Transition: false,
      },
    },
  })
}

describe('AppNav', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    setActivePinia(createPinia())
    vi.spyOn(notificationsAPI, 'getUnreadCount').mockResolvedValue({ unread_count: 0 })
  })

  it('shows the bell, switching to the unread variant with its count in the label', async () => {
    useAuthStore().user = user
    const wrapper = mountAppNav()
    await flushPromises()
    const link = wrapper.find('a[href="/notifications"]')
    expect(notificationsAPI.getUnreadCount).toHaveBeenCalledOnce()
    expect(link.find('.lucide-bell').exists()).toBe(true)

    useNotificationsStore().unreadCount = 2
    await wrapper.vm.$nextTick()
    expect(link.find('.lucide-bell-dot').exists()).toBe(true)
    expect(link.attributes('aria-label')).toBe('Notifications (2 unread)')
  })

  it('hides notifications from guests', () => {
    const wrapper = mountAppNav()
    expect(wrapper.find('a[href="/notifications"]').exists()).toBe(false)
    expect(notificationsAPI.getUnreadCount).not.toHaveBeenCalled()
  })

  it('keeps the mobile and desktop navigation breakpoints aligned', () => {
    const wrapper = mountAppNav()
    const desktopNav = wrapper.find('.hidden.lg\\:flex')
    const mobileMenuButton = wrapper.find('button[aria-haspopup="menu"]')

    expect(desktopNav.exists()).toBe(true)
    expect(mobileMenuButton.classes()).toContain('lg:hidden')
  })

  it('links the user menu Stats item to the signed-in user stats page', async () => {
    useAuthStore().user = user
    const wrapper = mountAppNav()

    await wrapper.find('button[aria-label="Open user menu"]').trigger('click')

    const link = required(wrapper.findAll('.dropdown-item').find((item) => item.text() === 'Stats'), 'Stats item')
    expect(link.attributes('href')).toBe('/profile/alex/stats')
  })

  it('shows the admin link in the user and mobile menus for staff users', async () => {
    const auth = useAuthStore()
    auth.user = { ...user, is_staff: true }
    const wrapper = mountAppNav()

    await wrapper.find('button[aria-label="Open user menu"]').trigger('click')

    const desktopAdminLink = required(wrapper.find('a[href="/admin/"]'), 'desktop admin link')
    expect(desktopAdminLink.attributes('target')).toBe('_blank')
    expect(desktopAdminLink.attributes('rel')).toContain('noopener')
    expect(desktopAdminLink.text()).toBe('Admin')
    expect(desktopAdminLink.find('svg').exists()).toBe(true)

    await wrapper.find('button[aria-label="Open navigation menu"]').trigger('click')

    const adminLinks = wrapper.findAll('a[href="/admin/"]')
    expect(adminLinks).toHaveLength(2)
    expect(adminLinks.at(1)?.attributes('target')).toBe('_blank')
  })

  it('hides the admin link from non-staff users', async () => {
    const auth = useAuthStore()
    auth.user = user
    const wrapper = mountAppNav()

    await wrapper.find('button[aria-label="Open user menu"]').trigger('click')
    await wrapper.find('button[aria-label="Open navigation menu"]').trigger('click')

    expect(wrapper.find('a[href="/admin/"]').exists()).toBe(false)
  })

  it('opens the complete authenticated mobile navigation and closes after selection', async () => {
    const auth = useAuthStore()
    auth.user = user
    const wrapper = mountAppNav()

    await wrapper.find('button[aria-label="Open navigation menu"]').trigger('click')

    expect(wrapper.find('.mobile-nav-link').exists()).toBe(true)
    expect(wrapper.findAll('.mobile-nav-link').map((link) => link.text())).toEqual([
      'Discover',
      'My Shows',
      'My Movies',
      'My Anime',
      'My Manga',
      'History',
      'Watchlist',
      'Calendar',
      'Data',
      'Settings',
      'Profile',
      'Stats',
      'Sign Out',
    ])

    await required(wrapper.findAll('a[href="/watchlist"]').at(-1), 'Watchlist link').trigger('click')
    expect((wrapper.vm as ComponentPublicInstance & { showMobileMenu: boolean }).showMobileMenu).toBe(false)
  })

  it('translates the desktop, library, user and mobile menus for authenticated users', async () => {
    usePreferencesStore().setLocale('es')
    useAuthStore().user = user
    const wrapper = mountAppNav()

    await wrapper.find('div.relative').trigger('mouseenter')
    await wrapper.find('button[aria-label="Abrir menú de usuario"]').trigger('click')

    expect(wrapper.findAll('.nav-link').map((link) => link.text())).toEqual([
      'Descubrir',
      'Biblioteca',
      'Historial',
      'Pendientes',
    ])
    expect(wrapper.findAll('.dropdown-item').map((item) => item.text())).toEqual([
      'Mis series',
      'Mis películas',
      'Mi anime',
      'Mi manga',
      'Perfil',
      'Estadísticas',
      'Listas',
      'Calendario',
      'Datos',
      'Ajustes',
      'Cerrar sesión',
    ])

    await wrapper.find('button[aria-label="Abrir menú de navegación"]').trigger('click')

    expect(wrapper.findAll('.mobile-nav-link').map((link) => link.text())).toEqual([
      'Descubrir',
      'Mis series',
      'Mis películas',
      'Mi anime',
      'Mi manga',
      'Historial',
      'Pendientes',
      'Calendario',
      'Datos',
      'Ajustes',
      'Perfil',
      'Estadísticas',
      'Cerrar sesión',
    ])
  })

  it('translates the guest links in the desktop and mobile menus', async () => {
    usePreferencesStore().setLocale('es')
    const wrapper = mountAppNav()

    await wrapper.find('button[aria-label="Abrir menú de navegación"]').trigger('click')

    expect(wrapper.find('a[href="/login"].btn-primary').text()).toBe('Iniciar sesión')
    expect(wrapper.find('a[href="/register"].btn-ghost').text()).toBe('Crear cuenta')
    expect(wrapper.findAll('.mobile-nav-link').map((link) => link.text())).toEqual([
      'Iniciar sesión',
      'Crear cuenta',
    ])
  })

  it('logs out and returns to the home view', async () => {
    const logout = vi.spyOn(authAPI, 'logout').mockResolvedValue()
    const auth = useAuthStore()
    auth.user = user
    const wrapper = mountAppNav()

    await wrapper.find('button[aria-label="Open navigation menu"]').trigger('click')
    await required(wrapper.findAll('.mobile-nav-link').at(-1), 'Sign out link').trigger('click')
    await flushPromises()
    await wrapper.vm.$router.isReady()

    expect(logout).toHaveBeenCalledOnce()
    expect(auth.user).toBe(null)
    expect(wrapper.vm.$router.currentRoute.value.path).toBe('/')
  })
})
