import * as T from "@radix-ui/react-tabs";
import type { ComponentProps } from "react";
import { cn } from "@/utils/cn";

export const Pestanas = T.Root;

export function ListaPestanas({ className, ...resto }: ComponentProps<typeof T.List>) {
  return <T.List className={cn("flex gap-1 border-b border-borde", className)} {...resto} />;
}

export function Pestana({ className, ...resto }: ComponentProps<typeof T.Trigger>) {
  return (
    <T.Trigger
      className={cn(
        "-mb-px cursor-pointer border-b-2 border-transparent px-4 py-2 text-sm font-medium text-tenue hover:text-bosque data-[state=active]:border-bosque data-[state=active]:text-bosque",
        className,
      )}
      {...resto}
    />
  );
}

export function PanelPestana({ className, ...resto }: ComponentProps<typeof T.Content>) {
  return <T.Content className={cn("pt-4", className)} {...resto} />;
}
