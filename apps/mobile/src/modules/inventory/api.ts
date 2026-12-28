import { authenticatedRequest, type InventoryItem } from "../../api";
import type {
  InventoryItemCreatePayload,
  InventoryItemUpdatePayload,
  StockMovement,
  StockMovementInput,
} from "./helpers";

export async function createInventoryItem(
  input: InventoryItemCreatePayload,
): Promise<InventoryItem> {
  return authenticatedRequest<InventoryItem>("/api/v1/inventory", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateInventoryItem(
  id: string,
  changes: Partial<InventoryItemUpdatePayload>,
): Promise<InventoryItem> {
  return authenticatedRequest<InventoryItem>(`/api/v1/inventory/${id}`, {
    method: "PATCH",
    body: JSON.stringify(changes),
  });
}

export async function deleteInventoryItem(id: string): Promise<void> {
  await authenticatedRequest<void>(`/api/v1/inventory/${id}`, {
    method: "DELETE",
  });
}

export async function getStockMovements(
  itemId: string,
  options: { limit?: number } = {},
): Promise<StockMovement[]> {
  const params = new URLSearchParams();
  if (options.limit !== undefined) {
    params.set("limit", String(options.limit));
  }
  const query = params.toString();
  return authenticatedRequest<StockMovement[]>(
    `/api/v1/inventory/${itemId}/movements${query ? `?${query}` : ""}`,
  );
}

export async function addStockMovement(
  itemId: string,
  input: StockMovementInput,
): Promise<StockMovement> {
  return authenticatedRequest<StockMovement>(
    `/api/v1/inventory/${itemId}/movements`,
    { method: "POST", body: JSON.stringify(input) },
  );
}

export async function deleteStockMovement(
  itemId: string,
  movementId: string,
): Promise<void> {
  await authenticatedRequest<void>(
    `/api/v1/inventory/${itemId}/movements/${movementId}`,
    { method: "DELETE" },
  );
}
