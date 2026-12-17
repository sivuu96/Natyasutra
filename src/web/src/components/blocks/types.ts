import type { Block, PageInfo } from "@/lib/contract.gen";

/** What every block component gets: its block from the API, the page it is on, and whether it is the first
 * block (its picture then loads first). */
export interface BlockProps {
  block: Block;
  page: PageInfo;
  first: boolean;
}
