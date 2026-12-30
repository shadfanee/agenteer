<script lang="ts">
	import { page } from '$app/state';
	import LogTable from '#lib/components/LogTable.svelte';
	import { logs } from '#lib/host.svelte.js';
</script>

<LogTable entries={logs.filter((entry) => entry.agentId === page.params.id)} />
