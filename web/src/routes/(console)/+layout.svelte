<script lang="ts">
	import FileText from '@lucide/svelte/icons/file-text';
	import Gauge from '@lucide/svelte/icons/gauge';
	import Settings from '@lucide/svelte/icons/settings';
	import Shield from '@lucide/svelte/icons/shield';
	import { page } from '$app/state';
	import AdminMenu from '#lib/components/AdminMenu.svelte';
	import { keepUpToDate, server } from '#lib/host.svelte.js';
	import RobotIcon from '#lib/components/RobotIcon.svelte';
	import TopBar from '#lib/components/TopBar.svelte';
	import { attempt } from '#lib/attempt.js';
	import { leave, signOut } from '#lib/session.js';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	const pages = [
		{ title: 'Dashboard', path: '/', icon: Gauge },
		{ title: 'Agents', path: '/agents/', icon: RobotIcon },
		{ title: 'Settings', path: '/settings/', icon: Settings },
		{ title: 'Logs', path: '/logs/', icon: FileText },
		{ title: 'Security', path: '/security/', icon: Shield }
	];

	/** An agent's own pages count as Agents. */
	const isCurrent = (path: string) => (path === '/' ? page.url.pathname === '/' : page.url.pathname.startsWith(path));

	$effect(keepUpToDate);

	async function signOutAndLeave() {
		if (await attempt(signOut())) leave();
	}
</script>

<TopBar>
	<div class="ml-auto"><AdminMenu signOut={signOutAndLeave} /></div>
</TopBar>

<div class="sm:grid sm:grid-cols-[12rem_1fr]">
	<!-- A column under the bar. On a phone it becomes a row, without icons so that it fits. -->
	<nav
		aria-label="Main"
		class="flex gap-0.5 overflow-x-auto border-b bg-sidebar p-2 text-sm sm:sticky sm:top-10 sm:h-[calc(100dvh-2.5rem)] sm:flex-col sm:border-r sm:border-b-0"
	>
		{#each pages as { title, path, icon: Icon } (path)}
			<a
				href={path}
				aria-current={isCurrent(path) ? 'page' : undefined}
				class={[
					'flex h-8 shrink-0 items-center gap-2 rounded-md px-2 outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset sm:gap-2.5',
					isCurrent(path) ? 'bg-sidebar-accent font-medium' : 'hover:bg-sidebar-accent/60'
				]}
			>
				<Icon class="hidden size-4 shrink-0 sm:block" />{title}
			</a>
		{/each}
	</nav>
	<main class="mx-auto w-full max-w-6xl min-w-0 px-4 py-6 sm:px-6">
		{#if !server.isReachable}
			<p role="alert" class="mb-6 rounded-lg border border-destructive/50 bg-card p-4 text-sm">
				The server can't be reached. Trying again…
			</p>
		{/if}
		{#if server.isLoaded}{@render children()}{/if}
	</main>
</div>
