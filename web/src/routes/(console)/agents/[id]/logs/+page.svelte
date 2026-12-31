<script lang="ts">
	import { page } from '$app/state';
	import LogBrowser from '#lib/components/LogBrowser.svelte';
</script>

<LogBrowser agentId={page.params.id} />
