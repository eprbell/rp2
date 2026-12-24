<!--- Copyright 2021 eprbell --->

<!--- Licensed under the Apache License, Version 2.0 (the "License"); --->
<!--- you may not use this file except in compliance with the License. --->
<!--- You may obtain a copy of the License at --->

<!---     http://www.apache.org/licenses/LICENSE-2.0 --->

<!--- Unless required by applicable law or agreed to in writing, software --->
<!--- distributed under the License is distributed on an "AS IS" BASIS, --->
<!--- WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. --->
<!--- See the License for the specific language governing permissions and --->
<!--- limitations under the License. --->

# RP2 Frequently Asked Questions (User)

## Table of Contents
* **[General Questions](#general-questions)**
  * [How to Verify that I Entered Data Correctly in the Input Spreadsheet?](#how-to-verify-that-i-entered-data-correctly-in-the-input-spreadsheet)
  * [How to Verify that Tax Computation is Correct?](#how-to-verify-that-tax-computation-is-correct)
  * [What Is the Timestamp Format?](#what-is-the-timestamp-format)
  * [What if I Don't Have the Spot Price for Some Transactions?](#what-if-i-dont-have-the-spot-price-for-some-transactions)
  * [What Tokens Does RP2 Support?](#what-tokens-does-rp2-support)
  * [What Accounting Methods Are Supported?](#what-accounting-methods-are-supported)
  * [Do Accounting Methods Use Universal or Per-Wallet Application](#do-accounting-methods-use-universal-or-per-wallet-application)
  * [How Do I Use Per-Wallet Application?](#how-do-i-use-per-wallet-application)
  * [What Counts as a Wallet?](#what-counts-as-a-wallet)
  * [Can I Change Accounting Method?](#can-i-change-accounting-method)
  * [What Countries Are Supported?](#what-countries-are-supported)
  * [How to Switch from Another Tax Software to RP2?](#how-to-switch-from-another-tax-software-to-rp2)
  * [Why Should I Use RP2 Instead of Another Software?](#why-should-i-use-rp2-instead-of-another-software)
  * [What's the Difference Between Rotki and RP2?](#whats-the-difference-between-rotki-and-rp2)
  * [Can I Avoid Writing the Input Spreadsheet Manually?](#can-i-avoid-writing-the-input-spreadsheet-manually)
  * [Can I Avoid Writing a Config File from Scratch?](#can-i-avoid-writing-a-config-file-from-scratch)
  * [Is My Tax Report Browsable?](#is-my-tax-report-browsable)
  * [How to Report a RP2 Bug Without Sharing Personal Information?](#how-to-report-a-rp2-bug-without-sharing-personal-information)
  * [What if I Don't Trust RP2 With My Crypto Data?](#what-if-i-dont-trust-rp2-with-my-crypto-data)
  * [Why Can't I Open the RP2 Output Report with Excel?](#why-cant-i-open-the-rp2-output-report-with-excel)
  * [Who is the Author of RP2?](#who-is-the-author-of-rp2)
  * [How to Pronounce RP2?](#how-to-pronounce-rp2)
  * [What Does RP2 Mean?](#what-does-rp2-mean)

* **[Tax Questions](#tax-questions)**
  * [What Events Are Taxable?](#what-events-are-taxable)
  * [Can I Avoid Paying Crypto Taxes?](#can-i-avoid-paying-crypto-taxes)
  * [Which Resources Can I Use to Learn About Crypto Taxes?](#which-resources-can-i-use-to-learn-about-crypto-taxes)
  * [Which Crypto Tax Forms to File?](#which-crypto-tax-forms-to-file)

* **[Tax Scenarios](#tax-scenarios)**
  * [What if I and My Spouse File Taxes Jointly?](#what-if-i-and-my-spouse-file-taxes-jointly)
  * [How to Handle a Transfer of Funds from a Wallet or Exchange to Another?](#how-to-handle-a-transfer-of-funds-from-a-wallet-or-exchange-to-another)
  * [If I Transfer Cryptocurrency Between Two Accounts I Own, Is the Fee Taxable?](#if-i-transfer-cryptocurrency-between-two-accounts-i-own-is-the-fee-taxable)
  * [How to Represent Fiat vs Crypto Transaction Fees?](#how-to-represent-fiat-vs-crypto-transaction-fees)
  * [How to Handle Conversion of a Cryptocurrency to Another?](#how-to-handle-conversion-of-a-cryptocurrency-to-another)
  * [How to Link the Two Sides of an Exchange?](#how-to-link-the-two-sides-of-an-exchange)
  * [How to Handle Airdrops?](#how-to-handle-airdrops)
  * [How to Handle Donations?](#how-to-handle-donations)
  * [How to Handle Gifts?](#how-to-handle-gifts)
  * [How to Handle Hard Forks?](#how-to-handle-hard-forks)
  * [How to Handle Miscellaneous Crypto Income?](#how-to-handle-miscellaneous-crypto-income)
  * [How to Handle Crypto Interest?](#how-to-handle-crypto-interest)
  * [How to Handle Income from Mining?](#how-to-handle-income-from-mining)
  * [How to Handle Income from Staking?](#how-to-handle-income-from-staking)
  * [How to Handle Locked or Delayed Staking Rewards?](#how-to-handle-locked-or-delayed-staking-rewards)
  * [How to Handle Losses from Staking?](#how-to-handle-losses-from-staking)
  * [How to Handle Income from Crypto Wages?](#how-to-handle-income-from-crypto-wages)
  * [How to Handle Crypto Rewards?](#how-to-handle-crypto-rewards)
  * [How to Handle Fee-only DeFi Transactions?](#how-to-handle-fee-only-defi-transactions)
  * [How to Handle DeFi Bridging?](#how-to-handle-defi-bridging)
  * [How to Handle DeFi Reflexive Tokens?](#how-to-handle-defi-reflexive-tokens)
  * [How to Handle DeFi Yield from Liquidity Pools](#how-to-handle-defi-yield-from-liquidity-pools)
  * [How to Handle NFTs?](#how-to-handle-nfts)
  * [How to Handle Margin Trading?](#how-to-handle-margin-trading)
  * [How to Handle Futures and Options?](#how-to-handle-futures-and-options)

## General Questions

### How to Verify that I Entered Data Correctly in the Input Spreadsheet?
In rp2_full_report.ods check the Account Balances table in the tax sheets, and make sure they match the actual balances of your accounts. If not, you probably have an error in the input file or missed some transactions.

### How to Verify that Tax Computation is Correct?
RP2 features [transparent computation](output_files.md#rp2-full-report-transparent-computation) and generates full computation details for every lot and lot fraction (a *lot* is a batch of crypto acquired at a specific price and time, e.g. a purchase; a *lot fraction* is the portion of a lot matched against a particular sale or other disposal), so that it's possible to verify step-by-step how RP2 reaches the final result.

### What Is the Timestamp Format?
A timestamp has a date with year (four digits), month and day, a time, and a time zone at the end, right after the time: a numeric offset (e.g. `-05:00`), `Z`, `UTC` or `GMT`. E.g. `2020-01-21 11:15:00+00:00`, `2020-01-21T11:15:00-05:00`, `20200121T111500Z` or `01/21/2020 11:15 PM -05:00`. The time has hours and minutes with a colon (e.g. `11:15`) or, right after a `T`, the other [ISO 8601](https://en.wikipedia.org/wiki/ISO_8601) forms: without colons, or with the hours only (e.g. `T1115` or `T11`). Not every ISO 8601 form works (e.g. week dates don't), and time zone names and abbreviations like `CST` or `America/Chicago` are rejected, because their meaning can depend on the computer. See [timestamps](input_files.md#timestamps) for the full rules and the forms that RP2 rejects.

### What if I Don't Have the Spot Price for Some Transactions?
In some cases exchange reports miss spot price information. In such situations you can retrieve historical price data from <!-- markdown-link-check-disable -->[Yahoo](https://finance.yahoo.com/quote/BTC-USD/history/)<!-- markdown-link-check-enable -->, [CoinMarketCap](https://coinmarketcap.com/currencies/bitcoin/historical-data/) and others.

### What Tokens Does RP2 Support?
The user adds the tokens to the `assets` field of the [config file](input_files.md#the-config-file): RP2 accepts as valid all the tokens present in this field. See also the question on [writing a config file from scratch](#can-i-avoid-writing-a-config-file-from-scratch).

### What Accounting Methods Are Supported?
Accounting methods vary country by country, as described in the [supported countries](supported_countries.md) document.

### Do Accounting Methods Use Universal or Per-Wallet Application?
RP2 can apply an accounting method in two ways:
* [universal application](https://www.forbes.com/sites/shehanchandrasekera/2020/09/17/what-crypto-taxpayers-need-to-know-about-fifo-lifo-hifo-specific-id/): all the lots of a coin form one pool, whatever wallet holds them, so a sale on Kraken can use a lot bought on Coinbase;
* per-wallet application (experimental): each [wallet](#what-counts-as-a-wallet) has its own lots, so a sale on Kraken can use only lots that are on Kraken.

Each country decides which one applies in each year, and RP2 selects it automatically: there is no command line option. The US uses per-wallet application from 2025 (see [USA](supported_countries.md#usa)), and all other countries use universal application in every year. See [How Do I Use Per-Wallet Application?](#how-do-i-use-per-wallet-application). Development is tracked in [issue #135](https://github.com/eprbell/rp2/issues/135).

### How Do I Use Per-Wallet Application?
RP2 uses it for a coin if the report reaches the first per-wallet year of the country (the *switch*: January 1st, 2025 in the US) and the coin has transactions in that year or later, or still holds units at the end of the report. The report ends on the `-t` date or, without `-t`, on the date of the last transaction in the report (with `-a`, of that coin only): it never depends on today's date. E.g. a report with `-t 2024-12-31` uses only universal application.

Such a report needs the country section of the [config file](input_files.md#the-config-file) (`country.us` for the US) with at least the `timezone` field: without it RP2 stops with an error, rather than falling back to universal application. The computation has three phases:
* **before the switch**: universal application, with the same results as a report that uses the same config file and ends before the switch;
* **at the switch**: the lots that universal application hasn't used up are assigned to the wallets that hold the coin, with the rule of the config file: an accounting method that sorts the lots and the order in which the wallets are filled, each up to its balance (`unused_basis_allocation_method` and `unused_basis_allocation_wallet_order`, which can be overridden for each coin). Lots are split as needed and each piece keeps its share of the cost basis of its lot (`fiat_in_with_fee`, fees included) and the acquisition date of its lot. E.g. with FIFO and the order Kraken, Coinbase: if Kraken holds 5 coins and the oldest unused lot has 3, Kraken gets those 3 and 2 coins of the next lot, and Coinbase gets the rest. If only one wallet holds the coin, it gets all the lots and no rule is needed; if several wallets hold it and there is no rule, RP2 stops with an error. This happens whenever a wallet holds the coin at the switch, even if the coin has no later transactions, and the [opening allocation report](output_files.md#opening-allocation-report-unused-basis-at-the-switch) shows the result;
* **after the switch**: each wallet has its own lots:
  * a sale or transfer uses only the lots of its wallet, selected with the accounting method of its year (`-m` or the `accounting_methods` section: the same method applies to sales and transfers). Selling or sending more than a wallet holds is an error, even if other wallets have funds (`-n` doesn't change this);
  * a transfer (intra-transaction) moves the selected lots to the destination wallet. They keep their cost basis and original acquisition date, so the holding period continues, and FIFO orders lots by acquisition date, not by arrival date. Lots that tie in the order of the method are taken as in universal application (see [Accounting Methods](supported_countries.md#accounting-methods));
  * the fee of a transfer (`crypto_sent` - `crypto_received`) is paid with the first units selected, and it's a disposal (see [this question](#if-i-transfer-cryptocurrency-between-two-accounts-i-own-is-the-fee-taxable)). If `crypto_received` is 0, everything sent is fee and the destination receives nothing;
  * transactions with the same timestamp are processed in this order: acquisitions, transfers, sales, so funds received at an instant can be sold at the same instant. Universal application uses another order: acquisitions, sales, transfers, and RP2 keeps it, so that the results of past years don't change. Within each of these groups both applications follow the order of the rows, and the artificial fee-only out-transaction that RP2 creates for the `crypto_fee` of a purchase comes after the rows of the input: e.g. with a purchase that has a crypto fee and a sale at the same instant, the sale takes its coins first, then the fee. So when a sale and a transfer fee have the same timestamp, the two applications can split the lots between them differently, with the same total: e.g. with FIFO, lots A (1 coin at $100) and B (1 coin at $200), then, at the same instant, a sale of 1 coin and a transfer from the wallet to itself with a fee of 0.25 coins. Universal application sells A and pays the fee with 0.25 coins of B; per-wallet application pays the fee with 0.25 coins of A and sells the other 0.75 coins of A and 0.25 coins of B. Both take $150 of cost basis, but the holding period of each event can differ.

`timezone` is your time zone (e.g. `America/New_York`): RP2 computes every date and year in it, also in the years before the switch: tax years, the accounting method of each year, the switch (which starts at midnight in this time zone), holding periods, the `-f` and `-t` filters and the dates in the reports. Timestamps can be in any time zone: e.g. with `America/New_York`, a sale at `2025-12-31T23:30:00-08:00` (11:30 PM in Los Angeles) happens on January 1st, 2026. Without `timezone` (in the countries that don't allow per-wallet application, and in US reports without it), the date of a transaction is the date of its timestamp in the timestamp's own time zone, as in RP2 1.7.2. So adding `timezone` can move a transaction near midnight to another day, and change the results of years before the switch: e.g. with `America/New_York`, a sale at `2024-01-01T03:00:00Z` moves from 2024 to December 31st, 2023.

In the [open positions report](output_files.md#open-positions-report-unrealized-gains) each wallet shows the actual cost basis of the units it holds at the end of the report.

Current limitations:
* a per-wallet history before the switch is not supported: before the switch RP2 always uses universal application;
* the allocation at the switch supports only a rule made of an accounting method and a wallet order (for each coin): assigning specific units to wallets, or importing an allocation made elsewhere, is not supported;
* the reports don't distinguish covered from noncovered assets, which is needed in the US to reconcile with Form 1099-DA and to fill the Form 8949 boxes;
* a transfer between two holders is treated like a transfer between two wallets of the same holder (the lots keep their cost basis), not as a gift or a sale;
* RP2 computes with 13 decimals, and so do the balances of the wallets: a transfer or sale of more than the wallet holds, even by 0.00000000001 coins, stops RP2 with an error that names it (`-n` allows negative balances before the switch, but a report that reaches the switch stops if a wallet holds less than nothing then). The input parser reads amounts with 11 decimals, and corrects their rounding when the spreadsheet empties a wallet (see [amounts](input_files.md#amounts)). Amounts with more than 13 decimals, which only the Python API accepts, can make the units of the wallets and of the unused lots differ at the switch by more than that: RP2 then stops with an error that shows the difference. Even when the totals match, they can leave units of the unused lots for no wallet, because a wallet counts as full when what it still needs is zero at 13 decimals: e.g. 8 wallets that hold 1.00000000000004 coins each get a lot of 1 coin each, and a lot of 0.00000000000032 coins is left. Or the lots can run out before every wallet is full, because when what is left of a lot is zero at 13 decimals, it goes to the wallet that takes the rest of the lot: e.g. 7 wallets that hold 1 coin each take a lot of 1.00000000000004 coins each, and the last lot leaves a wallet of 1.00000000000032 coins 0.00000000000028 coins short. RP2 then stops with an error that shows the units left (with their cost basis) or the units that get no lot, and names a wallet or a lot with more than 13 decimals.

### What Counts as a Wallet?
In RP2 a wallet is an exchange/holder pair: the `exchange` and `holder` of an in- or out-transaction, and the `from_exchange`/`from_holder` and `to_exchange`/`to_holder` of an intra-transaction. Each pair has its own balance and, in per-wallet application, its own lots. In the country section of the config file a wallet is written as `<exchange>/<holder>` (e.g. `Coinbase/Bob`).

RP2 knows only these names, not addresses, keys or accounts. So:
* wallets entered with the same exchange and holder are one wallet for RP2: e.g. two hardware wallets both entered as `Ledger`/`Bob` share their lots. To keep them apart, give each its own name (e.g. `Ledger 1` and `Ledger 2`) and add both names to the `exchanges` field of the config file;
* a wallet entered under two names is two wallets for RP2: record any movement between them as an intra-transaction;
* names must match the `exchanges` and `holders` fields of the config file exactly, including upper and lower case;
* the holder is part of the wallet: Alice's and Bob's accounts on the same exchange are two wallets.

How finely to split your holdings into wallets is a tax question, whose answer depends on the country (for the US see [USA](supported_countries.md#usa)). Whatever you choose, apply it consistently.

### Can I Change Accounting Method?
Yes, for countries that support more than one accounting method, you can select which one to use via the `-m` command line option, or you can use the `accounting_methods` section of the [config file](https://github.com/eprbell/rp2/blob/main/docs/input_files.md#the-config-file).

### What Countries Are Supported?
RP2 can be used in most countries: see the [supported countries](supported_countries.md) document for details.

### How to Switch from Another Tax Software to RP2?
In other words, how does RP2 handle transactions that were managed by other software in previous years? In this case the user can just leave out from the RP2 input spreadsheet the transactions and lots (individual acquisitions, such as purchases) that were already sold in previous years.

E.g. suppose the user's first year of trading BTC was 2020 and these were their transactions:

<ol type="a">
<li> 2020-2-5: buy 1 BTC</li>
<li> 2020-5-5: buy 2 BTC</li>
<li> 2020-8-1: sell 1.5 BTC</li>
<li> 2021: more transactions...</li>
</ol>

Let's also assume they didn't use RP2 for their 2020 taxes and they used the FIFO accounting method. This means they sold all of lot a) and 0.5 BTC from lot b).

So if they want to start using RP2 for their 2021 taxes, they would just leave out what they already sold and enter the following in the RP2 input spreadsheet:

* 2020-5-5: buy 1.5 BTC</li>
* 2021: more transactions...</li>

This is because a), part of b) and c) are already accounted for in the pre-RP2 system. The Notes column can be useful here: it can be used to describe why lot b) is partial.

Of course the user still needs to keep all the documentation for previous years as well as for the current year. Also they will need to keep the same accounting method they were using previously: to switch accounting method it is a good idea to speak to a tax professional first.

### Why Should I Use RP2 Instead of Another Software?
RP2 has all of the following features:
* 100% privacy-focused;
* 100% open-source;
* 100% free;
* 100% non-commercial;
* powerful and robust.

This means that with RP2 there are no transaction limits, no premium versions, no payment requests, no personal data sent to a server (at risk of being hacked), no account creation, no unauditable source code.

Additionally RP2 offers [transparent computation](output_files.md#rp2-full-report-transparent-computation) and generates full computation details for every lot fraction, so that it's possible to:
* verify step-by-step how RP2 reaches the final result;
* track down every lot fraction and its cost basis, gain/loss, and other accounting details, in case of an audit.

### What's the Difference Between Rotki and RP2?
One difference is that RP2 is 100% free and non-commercial, whereas Rotki is a commercial product: their free offering has transaction limits and other constraints that can be lifted by purchasing the premium product. Another difference relates to privacy protection: to access premium features in Rotki the user needs to open an account on the Rotki web site and pay them (thus disclosing some personal information to them), whereas on RP2 no personal information ever leaves the user's computer. See also the question on [what differentiates RP2 from other crypto tax software](#why-should-i-use-rp2-instead-of-another-software).

### Can I Avoid Writing the Input Spreadsheet Manually?
You can generate it automatically using [DaLI](https://github.com/eprbell/dali-rp2), the data loader and input generator for RP2.

### Can I Avoid Writing a Config File from Scratch?
You can generate it automatically using [DaLI](https://github.com/eprbell/dali-rp2), the data loader and input generator for RP2. Alternatively you can use [crypto_example.ini](../config/crypto_example.ini) as boilerplate and the [Input Files](input_files.md) document as reference.

### Is My Tax Report Browsable?
The rp2_full_report output contains full tax computation details. Part of its contents are hyperlinked to enable browsing: in LibreOffice, CTRL-click (on Mac, Command-click) on a cell to jump to the target. The browsable elements are:
  * taxable events and acquired lots in the *cryptocurrency* Tax sheet are hyperlinked to their definition line in the *cryptocurrency* In-Out sheet;
  * summary lines in the Summary sheet are hyperlinked to the first line of the given year in the *cryptocurrency* Tax sheet.

### How to Report a RP2 Bug Without Sharing Personal Information?
See the Reporting Bugs section in the [CONTRIBUTING](../CONTRIBUTING.md#reporting-bugs) document.

### What if I Don't Trust RP2 With My Crypto Data?
In other words, how to be sure RP2 is not malware/spyware? After all, Bitcoin's motto is *"don't trust, verify"*. RP2 is open-source and written in Python, so anybody with Python skills can inspect the code anytime: if RP2 were to try anything untoward (e.g. connecting to a server), someone would likely notice. However if you don't have the time, patience or skill to verify the code and you don't trust others to do so for you, you can still use RP2 in an isolated environment:
- start a fresh virtual machine with your OS of choice;
- install RP2 in the virtual machine;
- isolate the virtual machine: kill networking, shared directories and other mechanisms of outside communication;
- copy your crypto input data to the virtual machine via USB key or other physical medium (because the machine is now isolated);
- run RP2 in the virtual machine.

### Why Can't I Open the RP2 Output Report with Excel?
Some people have reported a problem when opening the rp2_full_report.ods file in Excel. RP2 generates ODS output using the pyexcel-ezodf library, which works well with [Libre Office](https://www.libreoffice.org/) and Open Office (both of which are free). If Excel is unable to open a RP2 file, try again with one of its free alternatives.

### Who is the Author of RP2?
The author of RP2 is a Silicon Valley veteran, a software engineer and bitcoiner who also dabbles in Quantum Computing.

### How to Pronounce RP2?
It's RP Square (see [What Does RP2 Mean](#what-does-rp2-mean)).

### What Does RP2 Mean?
It's a humorous reference to Warren Buffett’s claim that Bitcoin is [“rat poison squared”](https://www.cnbc.com/2018/05/05/warren-buffett-says-bitcoin-is-probably-rat-poison-squared.html). Other smart people occasionally made [famously](https://www.snopes.com/fact-check/paul-krugman-internets-effect-economy/) [wrong](https://libquotes.com/thomas-edison/quote/lbx5e7q) [remarks](https://en.wikipedia.org/wiki/Robert_Metcalfe#Incorrect_predictions) about technology: I have a feeling Buffett’s quote might end up among those.

## Tax Questions

### What Events Are Taxable?
Selling, swapping, donating, mining, staking, earning cryptocurrency are some common taxable events. For an up-to-date list in any given year, ask your tax professional. For additional information on taxable events read the <!-- markdown-link-check-disable -->[Cryptocurrency Tax FAQ](https://www.reddit.com/r/CryptoTax/comments/re6jal/cryptocurrency_tax_faq/)<!-- markdown-link-check-enable--> on Reddit and <!-- markdown-link-check-disable -->[CoinTracker's summary on crypto taxes](https://www.cointracker.io/blog/what-tax-forms-should-crypto-holders-file).<!-- markdown-link-check-enable-->

### Can I Avoid Paying Crypto Taxes?
No. The IRS has made it clear that [crypto taxes must be paid](https://www.irs.gov/newsroom/irs-reminds-taxpayers-to-report-virtual-currency-transactions). Various tax agencies in other jurisdictions have made similar statements.

### Which Resources Can I Use to Learn About Crypto Taxes?
A good starting point is the <!-- markdown-link-check-disable -->[Cryptocurrency Tax FAQ](https://www.reddit.com/r/CryptoTax/comments/re6jal/cryptocurrency_tax_faq/)<!-- markdown-link-check-enable--> on Reddit. Also read the question on [which tax forms to file](#which-crypto-tax-forms-to-file) and consult with your tax professional.

### Which Crypto Tax Forms to File?
RP2 tracks which lots are matched against which sales, how those lots are split when only part of a lot is sold, and it computes capital gains and losses, but it doesn't generate the final tax forms. The computed information is written to the tax_report_us output, which is intended for tax professionals: all taxable events are grouped in different tabs by type (mining, staking, selling, donating, etc.). Each tax event type has a specific tax treatment: your tax professional can transfer the information from the tax_report_us output tabs to the appropriate forms in any given year.

For additional information on which forms to file read:
<!-- markdown-link-check-disable -->
* [CoinTracker's summary on this topic](https://www.cointracker.io/blog/what-tax-forms-should-crypto-holders-file)
<!-- markdown-link-check-enable-->
* [IRS Virtual Currency FAQ](https://www.irs.gov/individuals/international-taxpayers/frequently-asked-questions-on-virtual-currency-transactions)

Also read the question on [crypto tax resources](#which-resources-can-i-use-to-learn-about-crypto-taxes).

## Tax Scenarios

### What if I and My Spouse File Taxes Jointly?
The names of people filing taxes jointly should be added to the holders section of the config file (which is used for validation) and also in the holder column of each transaction in the input file. With this information RP2 generates a joint output. Here's an example in which the people filing jointly are called Alice and Bob:
* [config/crypto_example.ini](../config/crypto_example.ini) (see Alice and Bob in the holders section)
* [input/crypto_example.ods](../input/crypto_example.ods) (see transactions moving BTC from Bob to Alice in the INTRA table of the BTC tab).

See the [input files](input_files.md) section of the documentation for format details.

### How to Handle a Transfer of Funds from a Wallet or Exchange to Another?
If the both the source and destination accounts belong to the same owner (or to [people filing jointly](#what-if-i-and-my-spouse-file-taxes-jointly)), use an intra-transaction. Otherwise, use an out-transaction. See the [input files](input_files.md) section of the documentation for format details.

### If I Transfer Cryptocurrency Between Two Accounts I Own, Is the Fee Taxable?
RP2 treats the crypto fee of an intra-transaction (`crypto_sent` - `crypto_received`) as a disposal of the units that paid it: it computes their gain or loss, which the tax_report_us output shows in the "Investment Expenses" tab. A transfer without a fee is not a taxable event, and only the fee is a disposal: the units that arrive keep their cost basis. A fee is a disposal also when it's worth less than RP2's precision (13 decimals), e.g. a fee in a token whose price collapsed: its proceeds are then zero and its cost basis is a loss. A fee of fewer coins than RP2's precision (less than 0.0000000000001 coins) is zero, whatever its value: the transfer has no fee. Ask your tax professional about how to handle this tab in any given year (for the US sources see [USA](supported_countries.md#usa)).

### How to Represent Fiat Vs Crypto Transaction Fees?
Here are the possible scenarios for in and out-transaction fees (intra-transactions fees are implicitly defined as `crypto_sent` - `crypto_received`):
* if the fee was paid in fiat: in an in-transaction, leave `crypto_fee` empty and use `fiat_fee` >= 0 (the two fields are mutually exclusive in an in-transaction: RP2 stops if both are given, also with `crypto_fee` 0); in an out-transaction, use `crypto_fee` 0 and `fiat_fee` >= 0 (RP2 logs a warning that `fiat_fee` doesn't match `crypto_fee` * `spot_price`; see [the `fiat_fee` of out-transactions](input_files.md#out-transaction-table-format) for when RP2 uses it);
* if the fee was paid in the same crypto as the transaction: use `crypto_fee` > 0 and `fiat_fee` empty: RP2 populates `fiat_fee` internally as `spot_price` * `crypto_fee`. Note that for in-transactions, the crypto fee comes out of the crypto amount of the in-transaction: RP2 models this by creating an additional, artificial, [fee-only out-transaction](#how-to-handle-fee-only-defi-transactions) in the amount of the crypto fee;
* if the fee was paid in the same crypto as the transaction, but the exchange reports a `fiat_fee` value that doesn't match `crypto_fee` (sometimes this occurs on some exchanges, like Coinbase): in an out-transaction, use `crypto_fee` > 0 and `fiat_fee` >= 0 (this generates a warning, but RP2 uses the `fiat_fee` given); an in-transaction can't have both, so give its `crypto_fee` and RP2 computes `fiat_fee` from it;
* if the fee was paid in a different crypto than the one the transaction is denominated in: use an additional [fee-only transaction](#how-to-handle-fee-only-defi-transactions) (`transaction_type` set to FEE), denominated in the new crypto.

### How to Handle Conversion of a Cryptocurrency to Another?
Converting from one cryptocurrency to another can be captured in RP2 by splitting the original transaction into two:
* a SELL-type out-transaction that describes selling the initial cryptocurrency into fiat, and
* a BUY-type in-transaction that describes buying the final cryptocurrency using fiat.

The holding period of the final cryptocurrency starts at the BUY-type in-transaction (for the US see [Income and Conversions](supported_countries.md#income-and-conversions)).

If there was a conversion fee and it was paid in crypto, choose one (and only one) applicable option among the following:
* if the crypto fee was paid with the crypto you are giving up (the *out-currency*), assign it to the `crypto_fee` field of the out-transaction, or
* if the crypto fee was paid with the crypto you are receiving (the *in-currency*), assign it to the `crypto_fee` field of the in-transaction, or
* if the crypto fee was paid with a third cryptocurrency (neither the one you gave up nor the one you received), create a new [fee-only transaction](#how-to-handle-fee-only-defi-transactions) (`transaction_type` set to FEE) denominated in that third currency.

If there was a conversion fee and it was paid in fiat, assign it to the `fiat_fee` of the in-transaction. RP2 doesn't use the `fiat_fee` of an out-transaction in the gain computation yet, except in the sale of a linked exchange in a country that allocates the costs of an exchange to its sale (the US from 2025, see below).

You can link the two transactions, so that RP2 knows that they are the two sides of one exchange: see [How to Link the Two Sides of an Exchange?](#how-to-link-the-two-sides-of-an-exchange). Some rules depend on it: e.g. in the US, from 2025, the costs of an exchange reduce the amount realized of the coin you give, instead of being part of the cost basis of the coin you receive.

See the [input files](input_files.md) section of the documentation for format details.

### How to Link the Two Sides of an Exchange?
A crypto-to-crypto exchange is a SELL of the coin you give and a BUY of the coin you receive (see [How to Handle Conversion of a Cryptocurrency to Another?](#how-to-handle-conversion-of-a-cryptocurrency-to-another)): without more information, RP2 can't tell it from an unrelated sale and purchase. To link the two transactions, use the optional columns of linked exchanges (see [input files](input_files.md#in-transaction-table-format)):
* give the SELL a `unique_id` (e.g. the id of the exchange in the records of the broker), and fill the `exchange_out_asset` and `exchange_out_unique_id` fields of the BUY with the asset and the `unique_id` of the SELL;
* a fee paid in a third coin to effect the exchange (a FEE out-transaction, e.g. 2 USDC) can be linked to the SELL the same way;
* if the broker withheld part of the coins you received, enter all the coins received in the `crypto_in` of the BUY, the withheld coins in its `crypto_fee`, and why the broker withheld them in its `withholding` field: `service_fee` if they paid for its services, `backup_withholding` if they are backup withholding. Without `withholding`, RP2 treats `crypto_fee` as a fee paid with coins you held before.

Example: on Coinbase you exchanged 30 ETH for 1 BTC, of which Coinbase withheld 0.001 BTC as its fee, and you paid a fee of 2 USDC. The ETH sheet has the SELL of 30 ETH, with `unique_id` x7; the BTC sheet has the BUY of 1 BTC, with `crypto_fee` 0.001, `exchange_out_asset` ETH, `exchange_out_unique_id` x7 and `withholding` service_fee; the USDC sheet has the FEE of 2 USDC, with `exchange_out_asset` ETH and `exchange_out_unique_id` x7. All the rows have the same timestamp, exchange and holder.

RP2 checks the links and stops with an error that names the rows if a link is wrong: e.g. there is no SELL with that unique id in the sheet of that asset, or more than one, or the rows have different timestamps. With these columns RP2 reads the sheets of all the assets, also with `-a`, to find the other side of each link.

What a link changes depends on the country:
* in the US, for exchanges on or after January 1st, 2025 (in your tax time zone), the costs of the exchange (the fees of the BUY, a cash fee of the SELL, the linked FEE transactions and the coins withheld as a service fee) reduce the amount realized of the coins you give, and aren't part of the cost basis of the coins you receive. Coins withheld by the broker are coins received, with no gain or loss: the BUY becomes a lot of the coins kept. Coins withheld for backup withholding are tax withheld, not a cost: RP2 logs their value. Coins paid as a fee from other holdings (a linked FEE, or a `crypto_fee` without `withholding`) are still disposed of, with their gain or loss. See [Exchanges from 2025](supported_countries.md#exchanges-from-2025) for the rules and their sources;
* before 2025 in the US, and in the other countries, the results are the same as without the link, and a `withholding` has no effect: RP2 warns about it.

The full report shows a note on each transaction that a link changes. Current limitations: an exchange has one withholding purpose, and its costs can't be more than the value of its sale (RP2 stops with an error).

### How to Handle Airdrops?
Use an in-transaction and mark the transaction type as AIRDROP. RP2 records the income at the timestamp and spot price you enter (for the moment to use in the US, see [Income and Conversions](supported_countries.md#income-and-conversions)). RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Donations?
Use an in-transaction (if receiving crypto) or out-transaction (if giving crypto) and mark the transaction type as DONATE. RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Gifts?
Use an in-transaction (if receiving crypto) or out-transaction (if giving crypto) and mark the transaction type as GIFT. RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Hard Forks?
Use an in-transaction and mark the transaction type as HARDFORK. RP2 records the income at the timestamp and spot price you enter (for the moment to use in the US, see [Income and Conversions](supported_countries.md#income-and-conversions)). RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Miscellaneous Crypto Income?
Miscellaneous income covers gains from reward programs like Coinbase Earn, etc. Use an in-transaction and mark the transaction type as INCOME. RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Crypto Interest?
Use an in-transaction and mark the transaction type as INTEREST. RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Income from Mining?
Use an in-transaction and mark the transaction type as MINING. RP2 records the income at the timestamp and spot price you enter (for the moment to use in the US, see [Income and Conversions](supported_countries.md#income-and-conversions)). RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Income from Staking?
Use an in-transaction and mark the transaction type as STAKING. RP2 records the income at the timestamp and spot price you enter (for the moment to use in the US, see [Income and Conversions](supported_countries.md#income-and-conversions)). RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Locked or Delayed Staking Rewards?
RP2 records staking income at the timestamp of the in-transaction, valued at its spot price, so the timestamp you enter decides when the income is taxed. For rewards that are locked or can't be withdrawn right away, the right moment depends on the rules of your country: e.g. in the US, for a cash-method taxpayer and rewards that can't be sold, exchanged or otherwise disposed of until a later date, it's that date (see [Income and Conversions](supported_countries.md#income-and-conversions), which also lists the cases that the US ruling doesn't settle). Enter each reward with the timestamp and spot price of that moment. If in doubt, ask a tax professional.

### How to Handle Losses from Staking?
This is useful to capture situations where the protocol penalizes users (e.g. when their node is offline for too long, etc.). Use an out-transaction and mark the transaction type as STAKING: e.g. if the protocol takes 0.5 coins away from your node, enter an out-transaction of type STAKING with `crypto_out_no_fee` 0.5 and `crypto_fee` 0. RP2 computes the gain or loss of the coins that leave, valued at the spot price you enter, as for the other out-transactions. RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. RP2 doesn't decide how a staking loss is taxed: that depends on the rules of your country, which may not settle it, so if in doubt ask a tax professional. Don't use a STAKING in-transaction with a negative `crypto_in` instead: an in-transaction must add coins, and RP2 stops with an error when it reads a STAKING in-transaction with a negative or zero `crypto_in`. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Income from Crypto Wages?
Use an in-transaction and mark the transaction type as WAGES. RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Crypto Rewards?
This applies to governance and incentive tokens (e.g. COMP) as well as other crypto rewards (e.g. credit card rewards or Coinbase rewards). Use an in-transaction and mark the transaction type as INCOME. RP2 will collect gain/loss computations for all such transactions in a tab in the tax_report_us output. Also read question on [which tax forms to file](#which-crypto-tax-forms-to-file) and see the [input files](input_files.md) section of the documentation for format details.

### How to Handle Fee-only DeFi Transactions?
DeFi opens up new scenarios that have their own tax implications. For example:
* a transaction calls a smart contract function that executes and costs some ETH or BNB;
* investment in a DEFI project where a percentage of invested tokens are "burned";
* send 100 CAKE from one BNB Smart Chain (BSC, formerly Binance Smart Chain) wallet to another: the fees are paid in BNB (the chain's native token), not in CAKE.

In RP2 such native crypto costs can be captured via an [OUT/FEE transaction](input_files.md#out-transaction-table-format).

Remember to use the Notes field to provide context about the nature of the transaction. See the [input files](input_files.md) section of the documentation for format details.

### How to Handle DeFi Bridging?
DeFi bridging is the process of moving cryptocurrency from one blockchain network to another (e.g. from Ethereum to Polygon) using a *bridge* protocol, typically by locking tokens on the source chain and receiving equivalent wrapped tokens on the destination chain. There is an ongoing debate on how to manage DeFi bridging from a tax perspective. I don't have a definitive answer to the question, but RP2's basic transaction types (BUY, SELL, FEE, etc.) can be used to describe many tax scenarios in different ways. Read the the [RP2 Defi Wiki](https://github.com/eprbell/rp2/wiki/DEFI-Brainstorming), the [RP2 Defi Brainstorming](https://github.com/eprbell/rp2/issues/4), and always double-check with your tax professional. If you have additional insight on this, feel free to contribute to the issue or open a new one.

### How to Handle DeFi Reflexive Tokens?
There is an ongoing debate on how to manage DeFi reflexive tokens from a tax perspective. I don't have a definitive answer to the question, but RP2's basic transaction types (BUY, SELL, FEE, etc.) can be used to describe many tax scenarios in different ways. Read the the [RP2 Defi Wiki](https://github.com/eprbell/rp2/wiki/DEFI-Brainstorming), the [RP2 Defi Brainstorming](https://github.com/eprbell/rp2/issues/4), and always double-check with your tax professional. If you have additional insight on this, feel free to contribute to the issue or open a new one.

### How to Handle DeFi Yield from Liquidity Pools?
DeFi opens up new scenarios, like liquidity pools, that have their own tax implications. For example:
* lock 100 DRIP forever and then get 1 DRIP per day back for a max of 365 days;
* buy a "node" that consumes 10 STRONG, but after that the node produces 0.1 STRONG per day, forever.

There is an ongoing debate on how to capture this scenario from a tax perspective: how is the locked-forever crypto handled? Are the first yields considered "recovered" capital and the following ones staking? I don't have a definitive answer to the question, but RP2's basic transaction types (BUY, SELL, FEE, etc.) can be used to describe many tax scenarios in different ways. Read the the [RP2 Defi Wiki](https://github.com/eprbell/rp2/wiki/DEFI-Brainstorming), the [RP2 Defi Brainstorming](https://github.com/eprbell/rp2/issues/4), and always double-check with your tax professional. If you have additional insight on this, feel free to contribute to the issue or open a new one.

### How to Handle NFTs?
RP2 treats NFTs like cryptocurrencies, that is as property. Use a unique asset type for each NFT, both in the config file and in the input spreadsheet (see the [input files](input_files.md) section of the documentation for format details): e.g. ETH_BORED_APE_4363. There is debate on whether NFTs should be treated as collectibles instead, but this has not been clarified officially by the IRS yet, to the best of my knowledge. Ask a tax professional for the correct answer in any given year.

### How to Handle Margin Trading?
Margin trading generates normal capital gains and losses, so it can be recorded using RP2's standard transaction types. For more information on this topic check <!-- markdown-link-check-disable -->[CoinTracker's guide to margin trading taxes](https://www.cointracker.io/blog/taxes-on-margin-trading-ultimate-guide)<!-- markdown-link-check-enable --> or ask a tax professional.

### How to Handle Futures and Options?
Calling for help on this question: if you have insight on this please open an issue or a PR.
