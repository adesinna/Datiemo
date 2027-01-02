import type { ComponentProps } from "react";

export function ActionButton(props: ComponentProps<"button">) {
  return (
    <button
      type="button"
      className="min-h-12 w-full cursor-pointer rounded-full bg-ink px-6 font-medium text-page outline-offset-4 focus-visible:outline-2 focus-visible:outline-ink aria-disabled:opacity-70 sm:w-auto"
      {...props}
    />
  );
}
