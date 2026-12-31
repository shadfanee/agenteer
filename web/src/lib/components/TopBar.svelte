<script lang="ts">
	import type { Snippet } from 'svelte';

	let { children }: { children?: Snippet } = $props();
</script>

<header class="sticky top-0 z-10 flex h-10 items-center bg-topbar px-4 text-sm text-white">
	<a href="/" class="flex h-10 items-center gap-2.5 font-semibold outline-none focus-visible:underline">
		<!-- The bar is dark in both themes, so the white icon is the one that stands out. -->
		<img src="/favicon-light.svg" alt="" class="size-6" />
		Agenteller
	</a>
	{@render children?.()}
</header>
