import type { Meta, StoryObj } from "@storybook/react";
import { Badge, ORDER_STATE_TONES } from "./badge";
import { Button } from "./button";
import { Card, CardContent, CardHeader, CardTitle } from "./card";
import { FieldError, Input, Label, Textarea } from "./input";
import { formatMoney } from "./money";
import { Spinner } from "./spinner";
import { Table, TBody, TD, TH, THead, TR } from "./table";

const meta: Meta = { title: "Atelier/Components" };
export default meta;

export const Buttons: StoryObj = {
  render: () => (
    <div className="flex flex-wrap items-center gap-3 p-6">
      <Button>Add to cart</Button>
      <Button variant="secondary">View details</Button>
      <Button variant="destructive">Refund order</Button>
      <Button variant="ghost">Cancel</Button>
      <Button size="sm">Small</Button>
      <Button size="lg">Checkout</Button>
      <Button disabled>Disabled</Button>
    </div>
  ),
};

export const Badges: StoryObj = {
  render: () => (
    <div className="flex flex-wrap gap-2 p-6">
      {Object.entries(ORDER_STATE_TONES).map(([state, tone]) => (
        <Badge key={state} tone={tone}>
          {state}
        </Badge>
      ))}
    </div>
  ),
};

export const ProductCard: StoryObj = {
  render: () => (
    <div className="max-w-sm p-6">
      <Card>
        <CardHeader>
          <CardTitle>Raku Bowl</CardTitle>
        </CardHeader>
        <CardContent className="flex items-center justify-between">
          <span className="text-ink/70">Hand-thrown, one of a kind.</span>
          <span className="font-semibold">{formatMoney(5000, "USD")}</span>
        </CardContent>
      </Card>
    </div>
  ),
};

export const FormFields: StoryObj = {
  render: () => (
    <div className="max-w-sm space-y-4 p-6">
      <div>
        <Label htmlFor="email">Email</Label>
        <Input id="email" placeholder="you@example.com" />
      </div>
      <div>
        <Label htmlFor="bio">Product description</Label>
        <Textarea id="bio" placeholder="Tell the story of this piece…" />
        <FieldError message="Description is required" />
      </div>
      <Spinner />
    </div>
  ),
};

export const OrdersTable: StoryObj = {
  render: () => (
    <div className="p-6">
      <Table>
        <THead>
          <TR>
            <TH>Order</TH>
            <TH>State</TH>
            <TH>Total</TH>
          </TR>
        </THead>
        <TBody>
          <TR>
            <TD>8f14…</TD>
            <TD>
              <Badge tone="success">paid</Badge>
            </TD>
            <TD>{formatMoney(12000, "USD")}</TD>
          </TR>
          <TR>
            <TD>77aa…</TD>
            <TD>
              <Badge tone="danger">cancelled</Badge>
            </TD>
            <TD>{formatMoney(5000, "USD")}</TD>
          </TR>
        </TBody>
      </Table>
    </div>
  ),
};
