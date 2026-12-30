import { toast } from 'svelte-sonner';

/** Runs a request and tells the user if it fails. Returns whether it worked. */
export async function attempt(request: Promise<unknown>, done?: string): Promise<boolean> {
	try {
		await request;
		if (done) toast.success(done);
		return true;
	} catch (error) {
		toast.error(error instanceof Error ? error.message : "That didn't work.");
		return false;
	}
}
