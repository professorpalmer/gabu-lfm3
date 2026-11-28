// VRAM lease feasibility (docs/research/hydra-20261029, design draft): one VMM range, the first half VRAM, the second
// half pinned host memory, like Bonsai's tiered KV. Fill it with a kernel, then move the top VRAM band to host memory
// at run time and back, several rounds, checking the data with a kernel and the driver's free VRAM after each step.
// pool mode: one host handle for the band, made and mapped once ahead (as a server would at launch).
// nvcc -O2 -arch=sm_89 -o vmm_lease_test vmm_lease_test.cu -lcuda      vmm_lease_test [total MiB] [lease MiB] [pool|each] [rounds]
#include <cuda.h>
#include <cuda_runtime.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>

#define CK(x) do { CUresult r_ = (x); if (r_ != CUDA_SUCCESS) { const char * s_; cuGetErrorString(r_, &s_); \
    printf("FAIL %s: %s (line %d)\n", #x, s_, __LINE__); exit(1); } } while (0)

__global__ void fill(unsigned * p, size_t n, unsigned salt) {
    for (size_t i = blockIdx.x * (size_t) blockDim.x + threadIdx.x; i < n; i += (size_t) gridDim.x * blockDim.x) p[i] = (unsigned) i * 2654435761u ^ salt;
}
__global__ void check(const unsigned * p, size_t n, unsigned salt, unsigned long long * bad) {
    for (size_t i = blockIdx.x * (size_t) blockDim.x + threadIdx.x; i < n; i += (size_t) gridDim.x * blockDim.x)
        if (p[i] != ((unsigned) i * 2654435761u ^ salt)) atomicAdd(bad, 1ull);
}
static double ms_since(std::chrono::steady_clock::time_point t0) {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
}
static size_t free_mib() { size_t f, t; cudaMemGetInfo(&f, &t); return f >> 20; }

int main(int argc, char ** argv) {
    const size_t total_mib = argc > 1 ? atoi(argv[1]) : 4096;
    const size_t lease_mib = argc > 2 ? atoi(argv[2]) : 1920;
    const bool pool = !(argc > 3 && argv[3][0] == 'e');
    const int rounds = argc > 4 ? atoi(argv[4]) : 3;
    cudaFree(0);
    CUmemAllocationProp pd = {}; pd.type = CU_MEM_ALLOCATION_TYPE_PINNED; pd.location.type = CU_MEM_LOCATION_TYPE_DEVICE; pd.location.id = 0;
    CUmemAllocationProp ph = pd; ph.location.type = CU_MEM_LOCATION_TYPE_HOST; ph.location.id = 0;
    size_t gran = 0; CK(cuMemGetAllocationGranularity(&gran, &pd, CU_MEM_ALLOC_GRANULARITY_MINIMUM));
    const size_t total = (total_mib << 20) / gran * gran, half = total / 2 / gran * gran, lease = (lease_mib << 20) / gran * gran;
    const size_t n_gran = total / gran, n_vram = half / gran, k = lease / gran, g0 = n_vram - k;
    printf("granularity %zu KiB, range %zu MiB (VRAM %zu + host %zu), lease %zu MiB, mode %s, %d rounds\n",
           gran >> 10, total >> 20, half >> 20, (total - half) >> 20, lease >> 20, pool ? "pool" : "each", rounds);
    CUmemAccessDesc ad = {}; ad.location.type = CU_MEM_LOCATION_TYPE_DEVICE; ad.location.id = 0; ad.flags = CU_MEM_ACCESS_FLAGS_PROT_READWRITE;

    CUdeviceptr va; CK(cuMemAddressReserve(&va, total, gran, 0, 0));
    std::vector<CUmemGenericAllocationHandle> h(n_gran, 0);   // per-granule handles outside the band
    for (size_t g = 0; g < n_gran; g++) {
        if (g >= g0 && g < n_vram) continue;  // the band: one VRAM handle below
        CK(cuMemCreate(&h[g], gran, g < n_vram ? &pd : &ph, 0));
        CK(cuMemMap(va + g * gran, gran, 0, h[g], 0));
    }
    CUmemGenericAllocationHandle band; CK(cuMemCreate(&band, lease, &pd, 0)); CK(cuMemMap(va + g0 * gran, lease, 0, band, 0));
    CK(cuMemSetAccess(va, total, &ad, 1));
    CUdeviceptr tmp; CK(cuMemAddressReserve(&tmp, lease, gran, 0, 0));
    CUdeviceptr pool_va = 0; CUmemGenericAllocationHandle hpool = 0;
    if (pool) {  // made and mapped once ahead (pins the memory now, not at lease time)
        auto tp = std::chrono::steady_clock::now();
        CK(cuMemCreate(&hpool, lease, &ph, 0));
        CK(cuMemAddressReserve(&pool_va, lease, gran, 0, 0));
        CK(cuMemMap(pool_va, lease, 0, hpool, 0)); CK(cuMemSetAccess(pool_va, lease, &ad, 1));
        printf("pool: %zu MiB host handle made and mapped ahead in %.1f ms\n", lease >> 20, ms_since(tp));
    }

    const size_t n = total / 4;
    unsigned long long * bad; cudaMallocManaged(&bad, sizeof(*bad));
    unsigned salt = 7;
    fill<<<1024, 256>>>((unsigned *) va, n, salt); cudaDeviceSynchronize();
    for (int r = 0; r < rounds; r++) {
        // lease: band VRAM -> host
        size_t f1 = free_mib();
        auto t0 = std::chrono::steady_clock::now();
        CUmemGenericAllocationHandle hhost;
        CUdeviceptr src;
        if (pool) { hhost = hpool; src = pool_va; }
        else { CK(cuMemCreate(&hhost, lease, &ph, 0)); CK(cuMemMap(tmp, lease, 0, hhost, 0)); CK(cuMemSetAccess(tmp, lease, &ad, 1)); src = tmp; }
        double t_prep = ms_since(t0);
        CK(cuMemcpyDtoD(src, va + g0 * gran, lease)); CK(cuCtxSynchronize());
        double t_copy = ms_since(t0) - t_prep;
        if (!pool) CK(cuMemUnmap(tmp, lease));
        CK(cuMemUnmap(va + g0 * gran, lease));
        CK(cuMemMap(va + g0 * gran, lease, 0, hhost, 0));
        CK(cuMemSetAccess(va + g0 * gran, lease, &ad, 1));
        CK(cuMemRelease(band));
        double t_lease = ms_since(t0);
        size_t f2 = free_mib();
        *bad = 0; check<<<1024, 256>>>((const unsigned *) va, n, salt, bad); cudaDeviceSynchronize();
        unsigned long long bad1 = *bad;
        salt += 4; fill<<<1024, 256>>>((unsigned *) va, n, salt); cudaDeviceSynchronize();  // write through the leased band
        // return: band host -> VRAM
        t0 = std::chrono::steady_clock::now();
        CK(cuMemCreate(&band, lease, &pd, 0)); CK(cuMemMap(tmp, lease, 0, band, 0)); CK(cuMemSetAccess(tmp, lease, &ad, 1));
        double t_prep2 = ms_since(t0);
        CK(cuMemcpyDtoD(tmp, va + g0 * gran, lease)); CK(cuCtxSynchronize());
        CK(cuMemUnmap(tmp, lease));
        CK(cuMemUnmap(va + g0 * gran, lease));
        CK(cuMemMap(va + g0 * gran, lease, 0, band, 0));
        CK(cuMemSetAccess(va + g0 * gran, lease, &ad, 1));
        if (!pool) CK(cuMemRelease(hhost));
        double t_ret = ms_since(t0);
        *bad = 0; check<<<1024, 256>>>((const unsigned *) va, n, salt, bad); cudaDeviceSynchronize();
        printf("round %d: lease %.1f ms (prep %.1f, copy %.1f = %.1f GB/s), VRAM free %zu -> %zu MiB, bad %llu | "
               "return %.1f ms (VRAM alloc+map %.1f), VRAM free %zu MiB, bad %llu (%s)\n",
               r, t_lease, t_prep, t_copy, lease / t_copy / 1e6, f1, f2, bad1, t_ret, t_prep2, free_mib(), *bad,
               cudaGetErrorString(cudaGetLastError()));
    }
    CK(cuMemUnmap(va, total));
    for (auto x : h) if (x) cuMemRelease(x);
    cuMemRelease(band);
    if (pool) { cuMemUnmap(pool_va, lease); cuMemRelease(hpool); cuMemAddressFree(pool_va, lease); }
    cuMemAddressFree(va, total); cuMemAddressFree(tmp, lease);
    printf("done\n");
    return 0;
}
