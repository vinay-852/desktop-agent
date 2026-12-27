// The icon set the design specifies: Lucide at 24 px with a 1.5 px stroke, from
// ui/assets/icons. Inlined as a sprite so an icon inherits currentColor, scales
// with the text, and needs no network request.
//
// Icons are decoration unless they carry meaning alone, so each one is
// aria-hidden; the label beside it is the accessible name.
import { ICONS } from "./iconData";

export type IconName = keyof typeof ICONS;

const SIZES = { sm: 14, md: 16, lg: 18, xl: 22 } as const;

export function Icon({
  name,
  size = "md",
  className,
  title,
}: {
  name: IconName;
  size?: keyof typeof SIZES;
  className?: string;
  /** Only when the icon is the sole carrier of meaning. */
  title?: string;
}) {
  const px = SIZES[size];
  const paths = ICONS[name];
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={px}
      height={px}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className ? `icon ${className}` : "icon"}
      aria-hidden={title ? undefined : true}
      role={title ? "img" : undefined}
      focusable="false"
    >
      {title ? <title>{title}</title> : null}
      {paths.map((d: string, index: number) => (
        <path key={index} d={d} />
      ))}
    </svg>
  );
}
