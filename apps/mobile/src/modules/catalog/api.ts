import { authenticatedRequest, type Service } from "../../api";
import type {
  Package,
  PackageCreatePayload,
  PackageUpdatePayload,
  ServicePayload,
  UpdateServicePayload,
} from "./helpers";

export async function getPackages(): Promise<Package[]> {
  return authenticatedRequest<Package[]>("/api/v1/packages");
}

export async function createPackage(
  input: PackageCreatePayload,
): Promise<Package> {
  return authenticatedRequest<Package>("/api/v1/packages", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updatePackage(
  id: string,
  changes: Partial<PackageUpdatePayload>,
): Promise<Package> {
  return authenticatedRequest<Package>(`/api/v1/packages/${id}`, {
    method: "PATCH",
    body: JSON.stringify(changes),
  });
}

export async function deletePackage(id: string): Promise<void> {
  await authenticatedRequest<void>(`/api/v1/packages/${id}`, {
    method: "DELETE",
  });
}

export async function createService(input: ServicePayload): Promise<Service> {
  return authenticatedRequest<Service>("/api/v1/services", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateService(
  id: string,
  changes: UpdateServicePayload,
): Promise<Service> {
  return authenticatedRequest<Service>(`/api/v1/services/${id}`, {
    method: "PATCH",
    body: JSON.stringify(changes),
  });
}

export async function deleteService(id: string): Promise<void> {
  await authenticatedRequest<void>(`/api/v1/services/${id}`, {
    method: "DELETE",
  });
}
