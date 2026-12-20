<template>
  <svg viewBox="0 0 640 258" aria-hidden="true" class="art" fill="none">
    <defs>
      <pattern id="mesh" width="68" height="36" patternUnits="userSpaceOnUse">
        <path
          d="M0 0 68 36M0 36 68 0"
          stroke="#73e7d8"
          opacity=".18"
          stroke-width=".7"
        />
        <circle r="1.4" cx="34" cy="18" fill="#6be8d3" opacity=".44" />
      </pattern>
      <linearGradient id="top" x2="1" y2=".4">
        <stop stop-color="#0b9f94" />
        <stop offset=".6" stop-color="#37dbbc" />
        <stop offset="1" stop-color="#a0ffe9" />
      </linearGradient>
      <linearGradient id="left">
        <stop stop-color="#169f9b" />
        <stop offset="1" stop-color="#086368" />
      </linearGradient>
      <linearGradient id="right">
        <stop stop-color="#09464f" />
        <stop offset="1" stop-color="#118480" />
      </linearGradient>
      <linearGradient id="face" x2="1" y2="1">
        <stop stop-color="#16404a" />
        <stop offset=".5" stop-color="#166568" />
        <stop offset="1" stop-color="#04232e" />
      </linearGradient>
      <radialGradient id="light">
        <stop stop-color="#39f6ce" stop-opacity=".4" />
        <stop offset="1" stop-color="#12b5a3" stop-opacity="0" />
      </radialGradient>
      <filter id="shine" x="-100%" y="-100%" width="300%" height="300%">
        <feGaussianBlur stdDeviation="4" />
      </filter>
      <g id="plane">
        <path
          d="M-100 0 0 -53 100 0 0 53Z"
          fill="url(#face)"
          stroke="#78ffde"
        />
        <path d="M-100 0 0 53V72L-100 19Z" fill="url(#left)" stroke="#31b7ad" />
        <path d="M100 0 0 53V72L100 19Z" fill="url(#right)" stroke="#46d8c0" />
        <path d="M-100 0 0 53 100 0" stroke="#afffed" stroke-width="1.4" />
        <g v-for="i in 13" :key="i">
          <path
            :d="'M' + (-94 + i * 5.6) + ' ' + (9 + i * 2.97) + 'v7'"
            stroke="#72ffdf"
            opacity=".6"
          />
        </g>
        <path
          d="M10 58l6-3m5-3 6-3m5-3 6-3"
          stroke="#71ffd1"
          stroke-width="3"
        />
      </g>
      <g id="node">
        <path d="M-23 0 0 -12 23 0 0 12Z" fill="url(#top)" />
        <path d="M-23 0 0 12v24l-23-12Z" fill="url(#left)" />
        <path d="M23 0 0 12v24l23-12Z" fill="url(#right)" />
        <path d="M-23 0 0 12 23 0M0 12v24" stroke="#81ffe2" />
      </g>
    </defs>
    <path fill="url(#mesh)" d="M0 0H640V258H0Z" />
    <ellipse cx="376" cy="144" rx="260" ry="170" fill="url(#light)" />
    <g stroke="#45e1ca" opacity=".55">
      <path
        d="M0 120l97 51 75-40 125 66m54-89-124-66-51 27L31-8m310 171-177 94M546-10 421 56l102 54 139-74M382 160l117 62 79-42 75 40M188 93l69-37M501 151l152-80M423 28l-59-31"
      />
      <path
        d="M-5 105l102 54 75-40 125 66m175-34 138-73M470 169l87 46L673 154M120 233l94-50 34 18 85-45M414 175l153 81"
        stroke-dasharray="4 5"
      />
    </g>
    <g fill="#9dffea">
      <circle
        v-for="([x, y], i) in [
          [97, 171],
          [172, 131],
          [227, 42],
          [499, 222],
          [578, 180],
          [523, 110],
          [176, 69],
          [329, 72],
          [214, 183],
          [557, 215],
        ]"
        :key="i"
        :cx="x"
        :cy="y"
        r="3.1"
      />
    </g>
    <g transform="translate(379 158)">
      <path
        v-for="s in [1.16, 1.3, 1.45]"
        :key="s"
        :transform="'scale(' + s + ')'"
        d="M-100 0 0-53 100 0 0 53Z"
        stroke="#37ceb5"
        opacity=".52"
      />
      <use href="#plane" />
      <use href="#plane" y="-34" />
      <use href="#plane" y="-68" />
      <path
        d="M-100 -68 0-121 100-68 0-15Z"
        fill="url(#top)"
        stroke="#cefff6"
      />
      <path d="M-86 -68 0-114 86-68 0-22Z" stroke="#fff" opacity=".65" />
      <g transform="matrix(1 .53 -1 .53 0 -68)" fill="#064750">
        <path d="M-28-22H-15L0-5 15-22H28V22H16V-6L0 12-16-6V22H-28Z" />
      </g>
      <g
        v-for="n in [0, 1]"
        :key="n"
        :transform="'translate(0 ' + -34 * n + ')'"
      >
        <path
          d="M-96-10 0 41 96-10"
          stroke="#44ffba"
          stroke-width="8"
          filter="url(#shine)"
        />
        <path d="M-96-10 0 41 96-10" stroke="#89ffe4" stroke-width="1.7" />
      </g>
    </g>
    <use href="#node" transform="translate(188 84) scale(.74)" />
    <use href="#node" transform="translate(566 126) scale(1.15)" />
    <use href="#node" transform="translate(229 201) scale(.52)" />
    <use href="#node" transform="translate(505 35) scale(.42)" />
  </svg>
</template>
