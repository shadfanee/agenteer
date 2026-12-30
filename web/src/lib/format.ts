const relative = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });
const calendar = new Intl.DateTimeFormat('en', { dateStyle: 'medium' });

/** Such as "4 minutes ago". */
export function timeAgo(date: Date, now = Date.now()): string {
	const minutes = Math.round((date.getTime() - now) / 60_000);
	if (minutes > -1) return 'just now';
	if (minutes > -60) return relative.format(minutes, 'minute');
	if (minutes > -24 * 60) return relative.format(Math.round(minutes / 60), 'hour');
	return relative.format(Math.round(minutes / 60 / 24), 'day');
}

/** Time since then, such as "1:05". */
export function duration(since: Date, now: number): string {
	const seconds = Math.max(0, Math.floor((now - since.getTime()) / 1000));
	return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

export const formatDate = (date: Date) => calendar.format(date);
