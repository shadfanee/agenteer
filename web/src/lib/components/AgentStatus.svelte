<script lang="ts">
	import type { AgentState } from '#lib/host.svelte.js';
	import StatusDot, { stateTitles } from './StatusDot.svelte';

	let { state }: { state: AgentState } = $props();

	const color = $derived(state === 'ready' ? 'green' : state === 'waking' ? 'orange' : 'gray');
</script>

<span class="inline-flex items-center gap-2">
	<StatusDot {color} pulses={state === 'waking'} />
	{stateTitles[state]}
</span>
