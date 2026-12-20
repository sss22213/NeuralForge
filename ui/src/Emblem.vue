<script setup>
import { colorTags, color } from "./lib";
defineProps({ name: String });
</script>
<template>
  <span class="emblem" :style="{ '--em': colorTags[color(name)] }"
    ><svg
      viewBox="0 0 32 32"
      width="30"
      height="30"
      fill="currentColor"
      aria-hidden="true"
    >
      <g v-if="color(name) == 0">
        <path
          d="M3 20 16 3v14zM18 8l11 12-11-3zM2 22q7 4 14 0t14 0q-5 9-14 6T2 22"
        />
      </g>
      <g v-if="color(name) == 1">
        <ellipse
          v-for="i in 7"
          :key="i"
          rx="4.4"
          ry="8"
          cx="16"
          cy="9.5"
          :transform="'rotate(' + (i * 360) / 7 + ' 16 16)'"
        />
        <circle cx="16" cy="16" fill="#fff3df" r="3.6" />
      </g>
      <path
        v-if="color(name) == 2"
        d="M15 1Q16 14 31 16Q17 16 15 31Q14 17 1 16Q14 14 15 1M25 1Q25 7 31 7Q26 7 25 13Q24 7 19 7Q25 6 25 1"
      />
      <path
        v-if="color(name) == 3"
        d="M1 27 14 4 20 15 13 19 15 14 8 27ZM12 27 23 11 32 27Z"
      />
      <g
        v-if="color(name) == 4"
        stroke="currentColor"
        stroke-width="3.5"
        stroke-linecap="round"
      >
        <path d="M4 14v4M10 9v14M16 4v24M22 11v11M28 13v6" />
      </g>
      <g v-if="color(name) == 5">
        <circle cx="16" cy="16" r="8" />
        <ellipse
          cx="16"
          cy="16"
          rx="16"
          ry="6"
          transform="rotate(-32 16 16)"
          stroke="currentColor"
          stroke-width="2.5"
          fill="none"
        />
      </g>
      <path
        v-if="color(name) == 6"
        d="M16 1 4 16h6L2 26h12v5h4v-5h12l-8-10h6Z"
      />
      <g
        v-if="color(name) == 7"
        fill="none"
        stroke="currentColor"
        stroke-width="2.6"
      >
        <ellipse
          v-for="i in 3"
          :key="i"
          cx="16"
          :cy="i * 6 + 4"
          rx="13"
          ry="5"
        />
      </g></svg
  ></span>
</template>
