<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import TopBar from '#lib/components/TopBar.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { session } from '#lib/session.js';

	let password = $state('');
	let field = $state<HTMLInputElement | null>(null);

	// The password is the only thing to do here, so typing can start right away.
	$effect(() => field?.focus());

	function signIn(event: SubmitEvent) {
		event.preventDefault();
		session.signIn();
		goto('/');
	}
</script>

<svelte:head><title>Sign in · Agenteller</title></svelte:head>

<div class="flex min-h-dvh flex-col">
	<TopBar>
		<span class="ml-auto text-xs text-white/70">{page.url.host}</span>
	</TopBar>

	<main class="flex flex-1 justify-center px-4 pt-[14vh] pb-10">
		<form
			onsubmit={signIn}
			class="h-fit w-full max-w-[26rem] overflow-hidden rounded-xl border bg-card shadow-[0_8px_24px_-8px_rgb(0_0_0/0.25)]"
		>
			<h1 class="border-b bg-muted px-4 py-3 text-sm font-semibold">Sign in</h1>
			<div class="grid gap-1.5 p-4">
				<Label for="password" class="font-normal">Admin password</Label>
				<Input id="password" type="password" autocomplete="current-password" required bind:value={password} bind:ref={field} />
				<p class="mt-0.5 text-xs text-muted-foreground">Not finished yet: any password works.</p>
			</div>
			<div class="flex justify-end border-t px-4 py-3">
				<Button type="submit" class="px-3">Sign in</Button>
			</div>
		</form>
	</main>
</div>
