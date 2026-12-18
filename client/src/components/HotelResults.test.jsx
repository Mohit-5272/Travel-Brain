import { expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { HotelResults } from "./HotelResults";

it("distinguishes dated hotel quotes, web estimates and missing nightly rates", () => {
  const quote = { provider: "Google Hotels", check_in: "2030-01-01", check_out: "2030-01-04" };
  render(<HotelResults data={[
    { ...quote, name: "First Inn", price_per_night_usd: 85 },
    { ...quote, name: "Second Inn", total_rate_usd: 255 },
    { name: "Saved Inn", price_per_night_usd: 65 },
  ]} />);
  expect(screen.getByText(/Option 1 · Google Hotels/)).toHaveTextContent("2030-01-01 to 2030-01-04");
  expect(screen.getByText("$85")).toBeInTheDocument();
  expect(screen.queryByText("$255")).not.toBeInTheDocument();
  expect(screen.getByText(/Option 3 · Estimated rates/)).toBeInTheDocument();
});
