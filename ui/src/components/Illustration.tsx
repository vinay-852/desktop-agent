// The empty, error, offline and blocked states each have their own drawing, as
// the design's asset index specifies. They are inlined so they need no request.
import { ILLUSTRATIONS } from "./illustrationData";

export type IllustrationName = keyof typeof ILLUSTRATIONS;

export function Illustration({ name, size = 96 }: { name: IllustrationName; size?: number }) {
  const markup = ILLUSTRATIONS[name];
  if (!markup) return null;
  return (
    <span
      className="illustration"
      aria-hidden="true"
      style={{ width: size, height: size }}
      // The markup is generated at build time from files in this repository, not
      // from user input or a model.
      dangerouslySetInnerHTML={{
        __html: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" width="${size}" height="${size}" fill="none">${markup}</svg>`,
      }}
    />
  );
}
