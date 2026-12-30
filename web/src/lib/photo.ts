const longestSide = 384; // as in the app

/** Turns a picture the user picked into a small JPEG. Throws if it isn't a picture. */
export async function shrink(file: File): Promise<Blob> {
	const picture = await createImageBitmap(file).catch(() => {
		throw new Error("That picture couldn't be used.");
	});
	const scale = Math.min(1, longestSide / Math.max(picture.width, picture.height));
	const canvas = document.createElement('canvas');
	canvas.width = Math.max(1, Math.round(picture.width * scale));
	canvas.height = Math.max(1, Math.round(picture.height * scale));
	const context = canvas.getContext('2d')!;
	context.fillStyle = 'white'; // a JPEG can't be see-through
	context.fillRect(0, 0, canvas.width, canvas.height);
	context.drawImage(picture, 0, 0, canvas.width, canvas.height);
	picture.close();
	return new Promise((resolve, reject) =>
		canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("That picture couldn't be used."))), 'image/jpeg', 0.85)
	);
}
