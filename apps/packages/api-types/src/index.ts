import type { components, paths } from "./schema";

export type { components, paths };

// Convenience aliases for the most-used shapes
export type TenantPublic = components["schemas"]["TenantPublic"];
export type ProductPublic = components["schemas"]["ProductPublic"];
export type ProductDetailPublic = components["schemas"]["ProductDetailPublic"];
export type VariantPublic = components["schemas"]["VariantPublic"];
export type OrderOut = components["schemas"]["OrderOut"];
export type OrderItemOut = components["schemas"]["OrderItemOut"];
export type CheckoutOut = components["schemas"]["CheckoutOut"];
export type CustomerMeOut = components["schemas"]["CustomerMeOut"];
export type OwnerMeOut = components["schemas"]["OwnerMeOut"];
export type AccessTokenOut = components["schemas"]["AccessTokenOut"];
export type ProductOut = components["schemas"]["ProductOut"];
export type VariantOut = components["schemas"]["VariantOut"];
export type AccountStatusOut = components["schemas"]["AccountStatusOut"];
export type AuditEntryOut = components["schemas"]["AuditEntryOut"];
export type TenantSettingsOut = components["schemas"]["TenantSettingsOut"];
export type MarketingCopyOut = components["schemas"]["MarketingCopyOut"];
export type StorefrontConfig = components["schemas"]["StorefrontConfig"];
