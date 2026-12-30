<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		title: string;
		/** Where to see all of it. */
		link?: { title: string; path: string };
		children: Snippet;
	}

	let { title, link, children }: Props = $props();
</script>

<section class="mb-8">
	<div class="mb-3 flex items-baseline justify-between gap-4">
		<h2 class="font-medium">{title}</h2>
		{#if link}
			<a href={link.path} class="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">{link.title}</a>
		{/if}
	</div>
	{@render children()}
</section>
