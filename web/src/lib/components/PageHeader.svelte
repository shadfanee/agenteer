<script lang="ts">
	import ArrowLeft from '@lucide/svelte/icons/arrow-left';
	import type { Snippet } from 'svelte';
	import { Button } from '#lib/components/ui/button/index.js';

	interface Props {
		title: string;
		description?: string;
		/** The page this one was opened from. Shows an arrow that goes back to it. */
		back?: { title: string; path: string };
		/** Shown right after the title, such as a status. */
		status?: Snippet;
		/** Buttons on the right. */
		children?: Snippet;
	}

	let { title, description, back, status, children }: Props = $props();
</script>

<svelte:head><title>{title} · Agenteller</title></svelte:head>

<header class="mb-6 flex flex-wrap items-end justify-between gap-4">
	<div class="min-w-0">
		<div class="flex items-center gap-2">
			{#if back}
				<Button href={back.path} variant="ghost" size="icon" class="-ml-2" aria-label="Back to {back.title}" title="Back to {back.title}">
					<ArrowLeft class="size-5" />
				</Button>
			{/if}
			<div class="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-1">
				<h1 class="min-w-0 text-2xl font-semibold tracking-tight break-words">{title}</h1>
				{@render status?.()}
			</div>
		</div>
		{#if description}<p class="mt-1 text-sm text-muted-foreground">{description}</p>{/if}
	</div>
	{@render children?.()}
</header>
