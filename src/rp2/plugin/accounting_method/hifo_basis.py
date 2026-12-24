# Copyright 2026 eprbell
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from rp2.abstract_accounting_method import AbstractFeatureBasedAccountingMethod, FeatureSortKey, get_cost_basis_per_unit, get_lot_sort_key
from rp2.in_transaction import InTransaction


# HIFO_BASIS (Highest Basis In, First Out) plugin. It takes first the lot with the highest cost basis per unit (see get_cost_basis_per_unit():
# fiat_in_with_fee / crypto_in, with purchase fees), with the tie rule of get_lot_sort_key(). Unlike HIFO, which sorts lots by spot_price,
# it counts purchase fees and an explicit fiat_in_with_fee of the input. Example: 1 coin bought at $100 with a $50 fee ($150 per coin) is
# taken before 1 coin bought at $120 without fees, while HIFO takes the $120 coin first.
class AccountingMethod(AbstractFeatureBasedAccountingMethod):
    def sort_key(self, lot: InTransaction) -> FeatureSortKey:
        return get_lot_sort_key(-get_cost_basis_per_unit(lot), lot)
