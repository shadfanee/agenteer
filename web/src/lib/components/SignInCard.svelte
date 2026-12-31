<!-- The page around a form for someone who isn't signed in yet. -->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import TopBar from '#lib/components/TopBar.svelte';
	import { Button } from '#lib/components/ui/button/index.js';

	let { title, button, submit, children }: { title: string; button: string; submit: () => Promise<void>; children: Snippet } =
		$props();

	let problem = $state('');
	let isSending = $state(false);

	async function send(event: SubmitEvent) {
		event.preventDefault();
		isSending = true;
		problem = '';
		try {
			await submit();
			await goto('/');
		} catch (error) {
			problem = error instanceof Error ? error.message : "That didn't work.";
		}
		isSending = false;
	}
</script>

<svelte:head><title>{title} · Agenteller</title></svelte:head>

<div class="flex min-h-dvh flex-col">
	<TopBar>
		<span class="ml-auto text-xs text-white/70">{page.url.host}</span>
	</TopBar>

	<main class="flex flex-1 justify-center px-4 pt-[14vh] pb-10">
		<form
			onsubmit={send}
			class="h-fit w-full max-w-[26rem] overflow-hidden rounded-xl border bg-card shadow-[0_8px_24px_-8px_rgb(0_0_0/0.25)]"
		>
			<h1 class="border-b bg-muted px-4 py-3 text-sm font-semibold">{title}</h1>
			<div class="grid gap-4 p-4">
				{@render children()}
				<p role="alert" class="text-xs text-destructive empty:hidden">{problem}</p>
			</div>
			<div class="flex justify-end border-t px-4 py-3">
				<Button type="submit" class="px-3" disabled={isSending}>{button}</Button>
			</div>
		</form>
	</main>
</div>
