<!-- A password field with an eye in it that shows what was typed. -->
<script lang="ts">
	import Eye from '@lucide/svelte/icons/eye';
	import EyeOff from '@lucide/svelte/icons/eye-off';
	import type { ComponentProps } from 'svelte';
	import { Input } from '#lib/components/ui/input/index.js';

	type Props = Omit<ComponentProps<typeof Input>, 'type' | 'class' | 'files' | 'value' | 'ref'> & {
		value: string;
		ref?: HTMLInputElement | null;
		isShown?: boolean;
	};

	let { value = $bindable(), ref = $bindable(null), isShown = $bindable(false), ...rest }: Props = $props();
</script>

<div class="relative">
	<!-- Edge has an eye of its own, which would be a second one. -->
	<Input
		{...rest}
		type={isShown ? 'text' : 'password'}
		class="pr-9 [&::-ms-reveal]:hidden"
		autocapitalize="none"
		spellcheck={false}
		bind:value
		bind:ref={() => ref, (element) => (ref = element as HTMLInputElement | null)}
	/>
	<button
		type="button"
		aria-label={isShown ? 'Hide password' : 'Show password'}
		onclick={() => (isShown = !isShown)}
		class="absolute inset-y-0 right-0 grid w-9 place-items-center rounded-r-lg text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset"
	>
		{#if isShown}<EyeOff class="size-4" />{:else}<Eye class="size-4" />{/if}
	</button>
</div>
