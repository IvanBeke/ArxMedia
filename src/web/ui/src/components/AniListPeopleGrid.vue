<template>
  <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3 text-sm">
    <a
      v-for="person in people"
      :key="`${person.id}-${person.role}`"
      :href="person.url"
      target="_blank"
      rel="noopener noreferrer"
      class="flex items-center gap-3 min-w-0 rounded-md hover:bg-surface-200/60 p-1 -m-1 transition-colors"
    >
      <img v-if="person.image_url" :src="person.image_url" :alt="person.name" class="w-14 h-14 rounded-md object-cover shrink-0" loading="lazy" decoding="async">
      <div v-else class="w-14 h-14 rounded-md bg-surface-200 shrink-0"></div>
      <div class="min-w-0">
        <p class="text-secondary truncate">{{ person.name }}</p>
        <p v-for="line in person.lines" :key="line" class="text-gray-500 truncate text-xs">{{ line }}</p>
      </div>
    </a>
  </div>
</template>

<script setup lang="ts">
defineProps<{ people: { id: number; name: string; image_url: string; url: string; role: string; lines: string[] }[] }>()
</script>
