/* Execute the kernel's actual D47 selection code against a mock boot-eMMC CID.
 * No network identifiers or host I/O: the msdc producer is mocked with the
 * live seed unit's fixture (see .specs/bob-m6-stable-mac-spec.md §5.5). */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stddef.h>
#define IN
#define OUT
#define TRUE 1
#define FALSE 0
#define ASSERT assert
#define MAC_ADDR_LEN 6
#define NULL_MAC_ADDR {0,0,0,0,0,0}
#define IS_BMCAST_MAC_ADDR(p) (((const unsigned char *)(p))[0] & 1)
#define EQUAL_MAC_ADDR(a,b) (!memcmp((a),(b),6))
#define COPY_MAC_ADDR(a,b) memcpy((a),(b),6)
#define DBGLOG(...) ((void)0)
#define OFFSET_OF offsetof
typedef int BOOLEAN;
typedef unsigned char UINT_8;
typedef unsigned int UINT_32;
typedef unsigned short UINT_16;
typedef UINT_16 *PUINT_16;
typedef UINT_8 *PUINT_8;
typedef UINT_8 PARAM_MAC_ADDRESS[6];
typedef struct { UINT_16 version, peer; UINT_8 aucMacAddress[6]; } WIFI_CFG_PARAM_STRUCT;
struct adapter { int fgIsEmbbededMacAddrValid; };
typedef struct {
    int fgIsMacAddrOverride;
    UINT_8 rMacAddrOverride[6];
    struct adapter *prAdapter;
} GLUE_INFO_T, *P_GLUE_INFO_T;
static unsigned int mock_cid[4], mock_psn;
static int msdc_fail, msdc_calls, nvram_error;
static UINT_8 nvram[6];
static struct adapter adapter;
static GLUE_INFO_T glue;
static int kalCfgDataRead16(P_GLUE_INFO_T unused, UINT_32 offset, PUINT_16 data) {
    (void)unused;
    assert(offset>=4 && offset<=8);
    if(nvram_error) return FALSE;
    memcpy(data,nvram+offset-4,2);
    return TRUE;
}
static int msdc_get_boot_emmc_cid(unsigned int out[4], unsigned int *psn) {
    msdc_calls++;
    if (msdc_fail) return -19;
    memcpy(out, mock_cid, sizeof(mock_cid));
    *psn = mock_psn;
    return 0;
}
/* KERNEL FUNCTIONS */
static void reset(void) {
    /* Live seed-unit fixture: CID 90014a4838473264040503a105605119,
     * PSN 0x03a10560 => expected derived MAC 02:30:03:a1:05:60. */
    mock_cid[0]=0x90014a48; mock_cid[1]=0x38473264;
    mock_cid[2]=0x040503a1; mock_cid[3]=0x05605119;
    mock_psn=0x03a10560;
    msdc_fail=msdc_calls=nvram_error=0;
    memset(nvram,0,sizeof(nvram));
    memset(&glue,0,sizeof(glue));
    memset(&adapter,0,sizeof(adapter));
    glue.prAdapter=&adapter;
}
static int select_address(PARAM_MAC_ADDRESS *out) {
    return kalRetrieveNetworkAddress(&glue,out);
}
int main(void) {
    PARAM_MAC_ADDRESS out, first;
    const UINT_8 fixture[6]={0x02,0x30,0x03,0xa1,0x05,0x60};
    const UINT_8 factory[6]={0,0x11,0x22,0x33,0x44,0x55};
    const UINT_8 zero[6]={0,0,0,0,0,0};
    static const unsigned int seeds[3]={0x00000001u,0x80000000u,0xffffffffu};
    int i;
    /* T1: factory NVRAM present -> factory bytes; msdc never consulted. */
    reset(); memcpy(nvram,factory,6);
    assert(select_address(&out) && !memcmp(out,factory,6) && !msdc_calls);
    /* T2: eFUSE valid + NVRAM zeroed -> FALSE; caller retains the eFUSE address. */
    reset(); adapter.fgIsEmbbededMacAddrValid=TRUE;
    assert(!select_address(&out) && !msdc_calls);
    /* T3: NVRAM zeroed, no eFUSE -> TRUE; the live-unit derived address,
     * hardcoded: 02:30:03:a1:05:60. */
    reset(); assert(select_address(&out) && !memcmp(out,fixture,6) && msdc_calls==1);
    /* T4: multicast NVRAM, no eFUSE -> derived bytes. */
    reset(); nvram[0]=1;
    assert(select_address(&out) && !memcmp(out,fixture,6));
    /* T5: NVRAM read error, no eFUSE -> derived bytes. */
    reset(); nvram_error=1;
    assert(select_address(&out) && !memcmp(out,fixture,6));
    /* T6: producer failure -> FALSE (caller keeps the pre-m6 uptime branch). */
    reset(); msdc_fail=1;
    assert(!select_address(&out));
    /* T7: producer succeeds but PSN is zero -> FALSE. */
    reset(); mock_psn=0;
    assert(!select_address(&out));
    /* T8: deterministic — two consecutive fallbacks give identical bytes. */
    reset(); assert(select_address(&out)); memcpy(first,out,6);
    assert(select_address(&out) && !memcmp(out,first,6));
    /* T9: locally-administered+unicast invariant holds for arbitrary seeds. */
    for(i=0;i<3;i++) {
        reset(); mock_psn=seeds[i];
        assert(select_address(&out) && (out[0] & 3)==2);
    }
    /* T10: MAC-address override still wins; msdc never consulted. */
    reset(); glue.fgIsMacAddrOverride=TRUE;
    memcpy(glue.rMacAddrOverride,factory,6);
    assert(select_address(&out) && !memcmp(out,factory,6) && !msdc_calls);
    /* T11: byte contract — MAC[2..5] are the big-endian PSN bytes. */
    reset(); assert(select_address(&out));
    assert(out[2]==(UINT_8)(mock_psn>>24) && out[3]==(UINT_8)(mock_psn>>16)
            && out[4]==(UINT_8)(mock_psn>>8) && out[5]==(UINT_8)mock_psn);
    /* Guard: the fixture PSN is nonzero so the reset() state is sane. */
    assert(memcmp(fixture,zero,6) && fixture[0]==0x02 && (fixture[0] & 3)==2);
    puts("PASS: factory/eFUSE/override priority, deterministic eMMC-CID fallback "
         "(02:30:03:a1:05:60), fail-closed on producer failure/PSN=0, LAA+unicast invariant");
    return 0;
}
