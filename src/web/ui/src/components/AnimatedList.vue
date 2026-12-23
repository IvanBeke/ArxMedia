<template>
  <TransitionGroup name="row" :tag="tag" class="relative" @before-leave="pinLeavingElement">
    <slot />
  </TransitionGroup>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ tag?: string }>(), { tag: 'div' })

// A leaving element is taken out of the flow, so it has to keep its current position and size.
function pinLeavingElement(element: Element) {
  const el = element as HTMLElement
  const { offsetLeft, offsetTop, offsetWidth, offsetHeight } = el
  Object.assign(el.style, {
    left: `${offsetLeft}px`,
    top: `${offsetTop}px`,
    width: `${offsetWidth}px`,
    height: `${offsetHeight}px`,
    margin: '0',
  })
}
</script>

<style>
@media (prefers-reduced-motion: no-preference) {
  .row-move,
  .row-enter-active,
  .row-leave-active {
    transition: transform 0.3s cubic-bezier(.2,.8,.2,1), opacity 0.3s;
  }
  .row-enter-from,
  .row-leave-to {
    opacity: 0;
    transform: translateY(0.75rem);
  }
  .row-leave-active {
    position: absolute;
  }
}
</style>
