"use client";

import HistoricalReport from "@/components/eleven/HistoricalReport";
import OwnerShell from "@/components/eleven/OwnerShell";
import { SectionLabel } from "@/components/eleven/EmptyPanels";
import DeliveryPriceConfirm from "@/components/store/DeliveryPriceConfirm";

export default function OwnerDeliveriesPage() {
  return (
    <OwnerShell title="Deliveries">
      <HistoricalReport focus="receiving" />
      <SectionLabel>What came in</SectionLabel>
      <DeliveryPriceConfirm />
    </OwnerShell>
  );
}