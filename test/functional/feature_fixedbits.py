#!/usr/bin/env python3
# Copyright (c) 2026-present The Bitcoin Core developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test the regtest options -fixedbits and -fixedsubsidy.

- Every block after genesis carries the fixed bits; a block with other bits is refused as bad-diffbits.
- No minimum-difficulty block is allowed after a 20-minute gap.
- The template's bits, target, and coinbasevalue, the last equal to the fixed subsidy at every height, past
  regtest's 150-block halving included.
- A coinbase paying more than the fixed subsidy is refused as bad-cb-amount.
- Malformed options are refused at startup.
"""
from decimal import Decimal

from test_framework.blocktools import create_block, create_coinbase
from test_framework.messages import COIN
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

# One below regtest's proof-of-work limit, so a block is still found in a few hashes, while a block carrying
# regtest's usual bits, 207fffff, is distinguishable from one carrying the fixed bits.
FIXED_BITS = "207ffffe"
FIXED_TARGET = "7ffffe" + "00" * 29
REGTEST_BITS = "207fffff"
SUBSIDY = 312_500_000


class FixedBitsTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.extra_args = [[f"-fixedbits={FIXED_BITS}", f"-fixedsubsidy={SUBSIDY}"]]

    def block_on_tip(self, *, bits, value=SUBSIDY, time_after_tip=1):
        """A solved block on the node's tip, its coinbase paying `value` satoshis."""
        node = self.nodes[0]
        tip = node.getblockheader(node.getbestblockhash())
        coinbase = create_coinbase(tip["height"] + 1)
        coinbase.vout[0].nValue = value
        block = create_block(int(tip["hash"], 16), coinbase, ntime=tip["time"] + time_after_tip)
        block.nBits = int(bits, 16)
        block.solve()
        return block

    def run_test(self):
        node = self.nodes[0]
        address = node.get_deterministic_priv_key().address

        self.log.info("Genesis keeps regtest's bits; the first template carries the fixed bits and subsidy")
        assert_equal(node.getblockheader(node.getblockhash(0))["bits"], REGTEST_BITS)
        template = node.getblocktemplate({"rules": ["segwit"]})
        assert_equal(template["bits"], FIXED_BITS)
        assert_equal(template["target"], FIXED_TARGET)
        assert_equal(template["coinbasevalue"], SUBSIDY)

        self.log.info("Blocks past regtest's 150-block halving carry the fixed bits and pay the fixed subsidy")
        self.generatetoaddress(node, 160, address)
        for height in [1, 149, 150, 151, 160]:
            block = node.getblock(node.getblockhash(height), 2)
            assert_equal(block["bits"], FIXED_BITS)
            paid = sum(output["value"] for output in block["tx"][0]["vout"])
            assert_equal(paid * COIN, Decimal(SUBSIDY))
        assert_equal(node.getblocktemplate({"rules": ["segwit"]})["coinbasevalue"], SUBSIDY)

        self.log.info("A block with other bits is refused as bad-diffbits")
        assert_equal(node.submitblock(self.block_on_tip(bits=REGTEST_BITS).serialize().hex()), "bad-diffbits")
        assert_equal(node.submitblock(self.block_on_tip(bits=FIXED_BITS).serialize().hex()), None)

        self.log.info("No minimum-difficulty block after a 20-minute gap")
        tip_time = node.getblockheader(node.getbestblockhash())["time"]
        node.setmocktime(tip_time + 25 * 60)
        assert_equal(node.getblocktemplate({"rules": ["segwit"]})["bits"], FIXED_BITS)
        late = self.block_on_tip(bits=REGTEST_BITS, time_after_tip=25 * 60)
        assert_equal(node.submitblock(late.serialize().hex()), "bad-diffbits")
        node.setmocktime(0)

        self.log.info("A coinbase paying more than the fixed subsidy is refused as bad-cb-amount")
        greedy = self.block_on_tip(bits=FIXED_BITS, value=SUBSIDY + 1)
        assert_equal(node.submitblock(greedy.serialize().hex()), "bad-cb-amount")

        self.log.info("Malformed options are refused at startup")
        self.stop_node(0)
        for args, message in [
            (["-fixedbits=1b068db"], "-fixedbits must be 8 hex digits, not '1b068db'."),
            (["-fixedbits=1b868db2"], "-fixedbits=1b868db2 is not a valid compact target."),
            (["-fixedbits=2100ffff"], "-fixedbits=2100ffff is easier than regtest's proof-of-work limit."),
            (["-fixedsubsidy=312500000"], "-fixedsubsidy is taken only with -fixedbits."),
        ]:
            node.assert_start_raises_init_error(extra_args=args, expected_msg=f"Error: {message}")


if __name__ == '__main__':
    FixedBitsTest(__file__).main()
