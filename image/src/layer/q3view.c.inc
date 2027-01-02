#include "q3view_spv.h"
#define V_TAB 1024
#define V_IMAGES 8
#define V_UNLIT 0xfcd1d946u

struct v_entry { uint64_t key; uint64_t v, lit; uint32_t n[4]; };
enum { V_IMAGE, V_VIEW, V_FRAME, V_SHADER, V_PIPE, V_SET, V_KINDS };
static struct v_entry v_tab[V_KINDS][V_TAB];
static struct v_cb { VkCommandBuffer cb; uint64_t target, pipe, set; VkRect2D area; int drawn; } v_cbs[16];
static qmutex v_lock;
static VkShaderModule v_module; static VkDevice v_device;
static int v_made, v_told;

static int v_active(void)
{
	static int on = -1;
	if (on >= 0) return on;
	char c[32] = { 0 };
	int f = open("/proc/self/comm", 0);
	if (f >= 0) { long n = read(f, c, sizeof c - 1); c[n > 0 ? n : 0] = 0; close(f); }
	on = envi("Q2VR_VIEW", envi("Q2VR_QUEST3", 0) && strstr(c, "vrcompositor") == c);
	if ((f = open("/var/lib/q2/rawshots", 0)) >= 0) { close(f); on = 0; }
	return on;
}
static struct v_entry *v_find(int kind, uint64_t key, int add)
{
	unsigned at = (unsigned)((key >> 4) * 2654435761u) % V_TAB;
	struct v_entry *free = 0;
	for (int i = 0; i < 32; i++) {
		struct v_entry *e = &v_tab[kind][(at + i) % V_TAB];
		if (e->key == key) return e;
		if (!e->key && !free) free = e;
	}
	if (!add) return 0;
	if (!free) free = &v_tab[kind][at];
	memset(free, 0, sizeof *free);
	free->key = key;
	return free;
}
static struct v_cb *v_cb_of(VkCommandBuffer cb)
{
	static unsigned next;
	for (int i = 0; i < 16; i++) if (v_cbs[i].cb == cb) return &v_cbs[i];
	struct v_cb *c = &v_cbs[next++ % 16];
	memset(c, 0, sizeof *c);
	c->cb = cb;
	return c;
}
static struct v_entry *v_picture(uint64_t view)
{
	struct v_entry *e = view ? v_find(V_VIEW, view, 0) : 0;
	return e ? v_find(V_IMAGE, e->v, 0) : 0;
}

static PFN_vkCreateImage vn_CreateImage; static PFN_vkCreateImageView vn_CreateImageView; static PFN_vkCreateFramebuffer vn_CreateFramebuffer;
static PFN_vkCreateShaderModule vn_CreateShaderModule; static PFN_vkCreateGraphicsPipelines vn_CreateGraphicsPipelines; static PFN_vkDestroyPipeline vn_DestroyPipeline;
static PFN_vkGetSwapchainImagesKHR vn_GetSwapchainImagesKHR; static PFN_vkUpdateDescriptorSets vn_UpdateDescriptorSets; static PFN_vkDestroyDevice vn_DestroyDevice;
static PFN_vkCmdBeginRenderPass vn_CmdBeginRenderPass; static PFN_vkCmdBeginRenderPass2 vn_CmdBeginRenderPass2, vn_CmdBeginRenderPass2KHR;
static PFN_vkCmdBeginRendering vn_CmdBeginRendering, vn_CmdBeginRenderingKHR; static PFN_vkCmdBindPipeline vn_CmdBindPipeline;
static PFN_vkCmdBindDescriptorSets vn_CmdBindDescriptorSets; static PFN_vkCmdDraw vn_CmdDraw; static PFN_vkCmdDrawIndexed vn_CmdDrawIndexed; static PFN_vkCmdDispatch vn_CmdDispatch; static PFN_vkCmdClearAttachments vn_CmdClearAttachments;

#define V_LENS 10
static struct v_lens { uint32_t k[7], n; } v_lens[V_LENS];
static const char *v_stream = "/dev/shm/quest3-stream.on";
static uint64_t v_looked, v_since; static int v_streams; static unsigned v_more, v_computed, v_cleared, v_skipped;

static void v_lens_tell(uint64_t now)
{
	char b[440]; int at = 0;
	for (int i = 0; i < V_LENS && v_lens[i].n && at < 380; i++) {
		uint32_t *k = v_lens[i].k;
		at += snprintf(b + at, sizeof b - at, " %ux %08x %08x %ux%u f%u>%ux%u", v_lens[i].n, k[0], k[1], k[2], k[3], k[4], k[5], k[6]);
	}
	if (at) qlog("lens: %u ms:%s, more %u, computed %u", (unsigned)((now - v_since) / 1000000), b, v_more, v_computed);
	if (v_cleared || v_skipped) qlog("lens: raw video kept out of the menus' picture, %u cleared, %u left out", v_cleared, v_skipped);
	memset(v_lens, 0, sizeof v_lens);
	v_more = v_computed = v_cleared = v_skipped = 0; v_since = now;
}
static int v_lens_on(uint64_t now)
{
	if (now - v_looked > 500000000ull || !v_looked) {
		int f = open(v_stream, 0), on = f >= 0;
		if (on) close(f);
		v_looked = now;
		if (on != v_streams) { v_lens_tell(now); v_streams = on; }
	}
	if (v_streams && now - v_since > 5000000000ull) v_lens_tell(now);
	return v_streams;
}
static int v_lens_same(const uint32_t *a, const uint32_t *b)
{
	for (int i = 0; i < 7; i++) if (a[i] != b[i]) return 0;
	return 1;
}
static void v_lens_note(VkCommandBuffer cb, uint64_t now)
{
	pthread_mutex_lock(&v_lock);
	if (v_lens_on(now)) {
		struct v_cb *c = v_cb_of(cb);
		struct v_entry *to = v_picture(c->target), *p = v_find(V_PIPE, c->pipe, 0), *s = v_find(V_SET, c->set, 0), *from = s ? v_picture(s->v) : 0;
		uint32_t k[7] = { p ? p->n[0] : 0, p ? p->n[1] : 0, from ? from->n[0] : 0, from ? from->n[1] : 0, from ? from->n[3] : 0, to ? to->n[0] : 0, to ? to->n[1] : 0 };
		int i = 0;
		if (k[6] >= 1000 || k[3] >= 3000) {
			while (i < V_LENS && v_lens[i].n && !v_lens_same(v_lens[i].k, k)) i++;
			if (i < V_LENS) { memcpy(v_lens[i].k, k, sizeof k); v_lens[i].n++; } else v_more++;
		}
	}
	pthread_mutex_unlock(&v_lock);
}

static int v_raw(VkCommandBuffer cb)
{
	VkRect2D area = { 0 };
	pthread_mutex_lock(&v_lock);
	struct v_cb *c = v_cb_of(cb);
	struct v_entry *to = v_streams ? v_picture(c->target) : 0, *s = v_find(V_SET, c->set, 0), *from = s ? v_picture(s->v) : 0;
	int first = !c->drawn++, raw = to && from && from->n[3] == VK_FORMAT_G8_B8R8_2PLANE_420_UNORM && (to->n[0] != DW || to->n[1] != DH);
	if (raw) area = c->area;
	if (raw && first && !vn_CmdClearAttachments) {
		struct dev *d = dev_of(cb);
		if (d) vn_CmdClearAttachments = (PFN_vkCmdClearAttachments)d->gdpa(d->dev, "vkCmdClearAttachments");
	}
	int clear = raw && first && area.extent.width && vn_CmdClearAttachments;
	if (clear) v_cleared++; else if (raw) v_skipped++;
	pthread_mutex_unlock(&v_lock);
	if (clear) {
		VkClearAttachment what = { VK_IMAGE_ASPECT_COLOR_BIT, 0 };
		VkClearRect where = { area, 0, 1 };
		vn_CmdClearAttachments(cb, 1, &what, 1, &where);
	}
	return raw;
}

static VkPipeline v_swap(VkCommandBuffer cb, uint32_t points, int indexed)
{
	VkPipeline ours = 0;
	pthread_mutex_lock(&v_lock);
	struct v_cb *c = v_cb_of(cb);
	struct v_entry *to = v_picture(c->target), *p = v_find(V_PIPE, c->pipe, 0), *s = v_find(V_SET, c->set, 0), *from = s ? v_picture(s->v) : 0;
	int size = to && to->n[2] == 1 && ((to->n[0] == 1920 && to->n[1] == 1080) || (to->n[0] == 960 && to->n[1] == 540));
	if (size && p && (from ? from->n[0] == DW && from->n[1] == DH : indexed)) {
		struct v_entry *seen = from ? v_find(V_VIEW, s->v, 0) : 0;
		ours = (VkPipeline)(seen && fmt_is_srgb(seen->n[0]) ? p->lit : p->v);
	}
	if (size && v_told < 12) {
		v_told++;
		qlog("screenshots: %s, %u points%s into %ux%u f%u as f%u from %ux%u f%u as f%u, shaders %08x %08x", ours ? "drawn straight" : "left alone", points, indexed ? " by number" : "", to->n[0], to->n[1], to->n[3], v_find(V_VIEW, c->target, 1)->n[0],
		     from ? from->n[0] : 0, from ? from->n[1] : 0, from ? from->n[3] : 0, from ? v_find(V_VIEW, s->v, 1)->n[0] : 0, p ? p->n[0] : 0, p ? p->n[1] : 0);
	}
	pthread_mutex_unlock(&v_lock);
	return ours;
}
static void v_ours(VkDevice dv, VkPipelineCache pc, const VkGraphicsPipelineCreateInfo *ci, const VkAllocationCallbacks *a, uint64_t *to, float curved)
{
	static const VkSpecializationMapEntry map[6] = { { 0, 0, 4 }, { 1, 4, 4 }, { 2, 8, 4 }, { 3, 12, 4 }, { 4, 16, 4 }, { 5, 20, 4 } };
	float k = envi("Q2VR_FOV", 110) / 100.0f;
	k = k < 1.0f ? 1.0f : k > 1.3f ? 1.3f : k;
	float view[6] = { 0.8391f * k, 1.3764f * k, 0.9657f * k, 1.4281f * k, envi("Q2VR_EYESWAP", 0) ? 1.0f : 0.0f, curved };
	VkSpecializationInfo values = { 6, map, sizeof view, view };
	VkPipelineShaderStageCreateInfo stages[4];
	VkGraphicsPipelineCreateInfo own = *ci;
	VkPipeline made = 0;
	if (ci->stageCount > 4) return;
	if (!v_module) {
		VkShaderModuleCreateInfo mi = { VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, 0, 0, sizeof q3view_spv, q3view_spv };
		VkResult r = vn_CreateShaderModule ? vn_CreateShaderModule(dv, &mi, 0, &v_module) : VK_ERROR_INITIALIZATION_FAILED;
		if (r) { v_module = 0; qlog("screenshots: no drawing step of our own (%d)", (int)r); return; }
		v_device = dv;
	}
	if (v_device != dv) return;
	for (uint32_t s = 0; s < ci->stageCount; s++) {
		stages[s] = ci->pStages[s];
		if (stages[s].stage == VK_SHADER_STAGE_FRAGMENT_BIT) { stages[s].pNext = 0; stages[s].flags = 0; stages[s].module = v_module; stages[s].pName = "main"; stages[s].pSpecializationInfo = &values; }
	}
	own.pStages = stages; own.flags &= ~(VkPipelineCreateFlags)VK_PIPELINE_CREATE_DERIVATIVE_BIT; own.basePipelineHandle = 0; own.basePipelineIndex = -1;
	VkResult r = vn_CreateGraphicsPipelines(dv, pc, 1, &own, a, &made);
	if (r) { if (made) vn_DestroyPipeline(dv, made, a); qlog("screenshots: the drawing step was refused (%d)", (int)r); return; }
	*to = (uint64_t)made;
	v_made++;
}

static VKAPI_ATTR VkResult VKAPI_CALL v_CreateImage(VkDevice dv, const VkImageCreateInfo *ci, const VkAllocationCallbacks *a, VkImage *im)
{
	VkResult r = vn_CreateImage(dv, ci, a, im);
	if (r) return r;
	pthread_mutex_lock(&v_lock);
	struct v_entry *e = v_find(V_IMAGE, (uint64_t)*im, 1);
	e->n[0] = ci->extent.width; e->n[1] = ci->extent.height; e->n[2] = ci->arrayLayers; e->n[3] = ci->format;
	pthread_mutex_unlock(&v_lock);
	return r;
}
static VKAPI_ATTR VkResult VKAPI_CALL v_GetSwapchainImagesKHR(VkDevice dv, VkSwapchainKHR s, uint32_t *n, VkImage *img)
{
	VkResult r = vn_GetSwapchainImagesKHR(dv, s, n, img);
	struct swapchain *c = sc_of(s);
	if (!img || r < 0 || !c) return r;
	pthread_mutex_lock(&v_lock);
	for (uint32_t i = 0; i < *n; i++) { struct v_entry *e = v_find(V_IMAGE, (uint64_t)img[i], 1); e->n[0] = c->ext.width; e->n[1] = c->ext.height; e->n[2] = 1; e->n[3] = c->fmt; }
	pthread_mutex_unlock(&v_lock);
	return r;
}
static VKAPI_ATTR VkResult VKAPI_CALL v_CreateImageView(VkDevice dv, const VkImageViewCreateInfo *ci, const VkAllocationCallbacks *a, VkImageView *v)
{
	VkResult r = vn_CreateImageView(dv, ci, a, v);
	if (r) return r;
	pthread_mutex_lock(&v_lock);
	struct v_entry *e = v_find(V_VIEW, (uint64_t)*v, 1);
	e->v = (uint64_t)ci->image; e->n[0] = ci->format;
	pthread_mutex_unlock(&v_lock);
	return r;
}
static VKAPI_ATTR VkResult VKAPI_CALL v_CreateFramebuffer(VkDevice dv, const VkFramebufferCreateInfo *ci, const VkAllocationCallbacks *a, VkFramebuffer *f)
{
	VkResult r = vn_CreateFramebuffer(dv, ci, a, f);
	if (r) return r;
	pthread_mutex_lock(&v_lock);
	v_find(V_FRAME, (uint64_t)*f, 1)->v = !(ci->flags & VK_FRAMEBUFFER_CREATE_IMAGELESS_BIT) && ci->attachmentCount ? (uint64_t)ci->pAttachments[0] : 0;
	pthread_mutex_unlock(&v_lock);
	return r;
}
static VKAPI_ATTR VkResult VKAPI_CALL v_CreateShaderModule(VkDevice dv, const VkShaderModuleCreateInfo *ci, const VkAllocationCallbacks *a, VkShaderModule *m)
{
	VkResult r = vn_CreateShaderModule(dv, ci, a, m);
	if (r) return r;
	uint32_t h = 2166136261u;
	for (size_t i = 0; i < ci->codeSize / 4; i++) h = (h ^ ci->pCode[i]) * 16777619u;
	pthread_mutex_lock(&v_lock);
	v_find(V_SHADER, (uint64_t)*m, 1)->n[0] = h;
	pthread_mutex_unlock(&v_lock);
	return r;
}
static VKAPI_ATTR VkResult VKAPI_CALL v_CreateGraphicsPipelines(VkDevice dv, VkPipelineCache pc, uint32_t n, const VkGraphicsPipelineCreateInfo *ci, const VkAllocationCallbacks *a, VkPipeline *p)
{
	VkResult r = vn_CreateGraphicsPipelines(dv, pc, n, ci, a, p);
	if (r) return r;
	pthread_mutex_lock(&v_lock);
	for (uint32_t i = 0; i < n; i++) {
		struct v_entry *e = v_find(V_PIPE, (uint64_t)p[i], 1);
		e->v = e->lit = 0;
		for (uint32_t s = 0; s < ci[i].stageCount; s++) {
			struct v_entry *m = v_find(V_SHADER, (uint64_t)ci[i].pStages[s].module, 0);
			if (ci[i].pStages[s].stage == VK_SHADER_STAGE_VERTEX_BIT) e->n[0] = m ? m->n[0] : 1;
			if (ci[i].pStages[s].stage == VK_SHADER_STAGE_FRAGMENT_BIT) e->n[1] = m ? m->n[0] : 1;
		}
		if (e->n[1] == V_UNLIT) { v_ours(dv, pc, &ci[i], a, &e->v, 1.0f); v_ours(dv, pc, &ci[i], a, &e->lit, 0.0f); }
	}
	pthread_mutex_unlock(&v_lock);
	return r;
}
static VKAPI_ATTR void VKAPI_CALL v_DestroyPipeline(VkDevice dv, VkPipeline p, const VkAllocationCallbacks *a)
{
	VkPipeline ours = 0, lit = 0;
	pthread_mutex_lock(&v_lock);
	struct v_entry *e = p ? v_find(V_PIPE, (uint64_t)p, 0) : 0;
	if (e) { ours = (VkPipeline)e->v; lit = (VkPipeline)e->lit; e->v = e->lit = 0; e->n[0] = e->n[1] = 0; }
	pthread_mutex_unlock(&v_lock);
	if (ours) vn_DestroyPipeline(dv, ours, a);
	if (lit) vn_DestroyPipeline(dv, lit, a);
	vn_DestroyPipeline(dv, p, a);
}
static VKAPI_ATTR void VKAPI_CALL v_DestroyDevice(VkDevice dv, const VkAllocationCallbacks *a)
{
	pthread_mutex_lock(&v_lock);
	if (dv && dv == v_device) {
		struct dev *d = dev_of(dv);
		PFN_vkDestroyShaderModule gone = d ? (PFN_vkDestroyShaderModule)d->gdpa(dv, "vkDestroyShaderModule") : 0;
		for (int i = 0; i < V_TAB; i++) {
			if (v_tab[V_PIPE][i].v) vn_DestroyPipeline(dv, (VkPipeline)v_tab[V_PIPE][i].v, 0);
			if (v_tab[V_PIPE][i].lit) vn_DestroyPipeline(dv, (VkPipeline)v_tab[V_PIPE][i].lit, 0);
			v_tab[V_PIPE][i].v = v_tab[V_PIPE][i].lit = 0;
		}
		if (gone) gone(dv, v_module, 0);
		v_module = 0; v_device = 0;
		memset(v_tab, 0, sizeof v_tab);
	}
	pthread_mutex_unlock(&v_lock);
	vn_DestroyDevice(dv, a);
}
static VKAPI_ATTR void VKAPI_CALL v_UpdateDescriptorSets(VkDevice dv, uint32_t n, const VkWriteDescriptorSet *w, uint32_t nc, const VkCopyDescriptorSet *c)
{
	pthread_mutex_lock(&v_lock);
	for (uint32_t i = 0; i < n; i++)
		if (w[i].dstBinding == 9 && !w[i].dstArrayElement && w[i].descriptorCount && (w[i].descriptorType == VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE || w[i].descriptorType == VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER))
			v_find(V_SET, (uint64_t)w[i].dstSet, 1)->v = (uint64_t)w[i].pImageInfo[0].imageView;
	pthread_mutex_unlock(&v_lock);
	vn_UpdateDescriptorSets(dv, n, w, nc, c);
}
static void v_pass(VkCommandBuffer cb, uint64_t view, VkRect2D area)
{
	pthread_mutex_lock(&v_lock);
	struct v_cb *c = v_cb_of(cb);
	c->target = view; c->area = area; c->drawn = 0;
	pthread_mutex_unlock(&v_lock);
}
static void v_begin(VkCommandBuffer cb, const VkRenderPassBeginInfo *b)
{
	pthread_mutex_lock(&v_lock);
	struct v_entry *f = v_find(V_FRAME, (uint64_t)b->framebuffer, 0);
	uint64_t view = f ? f->v : 0;
	pthread_mutex_unlock(&v_lock);
	for (const VkBaseInStructure *p = b->pNext; p; p = p->pNext)
		if (p->sType == VK_STRUCTURE_TYPE_RENDER_PASS_ATTACHMENT_BEGIN_INFO && ((const VkRenderPassAttachmentBeginInfo *)p)->attachmentCount) view = (uint64_t)((const VkRenderPassAttachmentBeginInfo *)p)->pAttachments[0];
	v_pass(cb, view, b->renderArea);
}
static VKAPI_ATTR void VKAPI_CALL v_CmdBeginRenderPass(VkCommandBuffer cb, const VkRenderPassBeginInfo *b, VkSubpassContents c) { v_begin(cb, b); vn_CmdBeginRenderPass(cb, b, c); }
static VKAPI_ATTR void VKAPI_CALL v_CmdBeginRenderPass2(VkCommandBuffer cb, const VkRenderPassBeginInfo *b, const VkSubpassBeginInfo *s) { v_begin(cb, b); vn_CmdBeginRenderPass2(cb, b, s); }
static VKAPI_ATTR void VKAPI_CALL v_CmdBeginRenderPass2KHR(VkCommandBuffer cb, const VkRenderPassBeginInfo *b, const VkSubpassBeginInfo *s) { v_begin(cb, b); vn_CmdBeginRenderPass2KHR(cb, b, s); }
static VKAPI_ATTR void VKAPI_CALL v_CmdBeginRendering(VkCommandBuffer cb, const VkRenderingInfo *i) { v_pass(cb, i->colorAttachmentCount ? (uint64_t)i->pColorAttachments[0].imageView : 0, i->renderArea); vn_CmdBeginRendering(cb, i); }
static VKAPI_ATTR void VKAPI_CALL v_CmdBeginRenderingKHR(VkCommandBuffer cb, const VkRenderingInfo *i) { v_pass(cb, i->colorAttachmentCount ? (uint64_t)i->pColorAttachments[0].imageView : 0, i->renderArea); vn_CmdBeginRenderingKHR(cb, i); }
static VKAPI_ATTR void VKAPI_CALL v_CmdBindPipeline(VkCommandBuffer cb, VkPipelineBindPoint bp, VkPipeline p)
{
	if (bp == VK_PIPELINE_BIND_POINT_GRAPHICS) { pthread_mutex_lock(&v_lock); v_cb_of(cb)->pipe = (uint64_t)p; pthread_mutex_unlock(&v_lock); }
	vn_CmdBindPipeline(cb, bp, p);
}
static VKAPI_ATTR void VKAPI_CALL v_CmdBindDescriptorSets(VkCommandBuffer cb, VkPipelineBindPoint bp, VkPipelineLayout pl, uint32_t first, uint32_t n, const VkDescriptorSet *s, uint32_t nd, const uint32_t *d)
{
	if (bp == VK_PIPELINE_BIND_POINT_GRAPHICS && !first && n) { pthread_mutex_lock(&v_lock); v_cb_of(cb)->set = (uint64_t)s[0]; pthread_mutex_unlock(&v_lock); }
	vn_CmdBindDescriptorSets(cb, bp, pl, first, n, s, nd, d);
}
static VkPipeline v_before(VkCommandBuffer cb, uint32_t points, int indexed)
{
	if (!v_made) return 0;
	VkPipeline ours = v_swap(cb, points, indexed);
	if (ours) vn_CmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, ours);
	return ours;
}
static void v_after(VkCommandBuffer cb, VkPipeline ours)
{
	if (!ours) return;
	pthread_mutex_lock(&v_lock);
	VkPipeline theirs = (VkPipeline)v_cb_of(cb)->pipe;
	pthread_mutex_unlock(&v_lock);
	vn_CmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, theirs);
}
static VKAPI_ATTR void VKAPI_CALL v_CmdDispatch(VkCommandBuffer cb, uint32_t x, uint32_t y, uint32_t z)
{
	pthread_mutex_lock(&v_lock); if (v_streams) v_computed++; pthread_mutex_unlock(&v_lock);
	vn_CmdDispatch(cb, x, y, z);
}
static VKAPI_ATTR void VKAPI_CALL v_CmdDraw(VkCommandBuffer cb, uint32_t n, uint32_t ic, uint32_t fv, uint32_t fi) { v_lens_note(cb, now_ns()); if (v_raw(cb)) return; VkPipeline o = v_before(cb, n, 0); vn_CmdDraw(cb, n, ic, fv, fi); v_after(cb, o); }
static VKAPI_ATTR void VKAPI_CALL v_CmdDrawIndexed(VkCommandBuffer cb, uint32_t n, uint32_t ic, uint32_t fi, int32_t vo, uint32_t fin) { v_lens_note(cb, now_ns()); if (v_raw(cb)) return; VkPipeline o = v_before(cb, n, 1); vn_CmdDrawIndexed(cb, n, ic, fi, vo, fin); v_after(cb, o); }

static const struct { const char *name; void *fn; void **next; } v_fns[] = {
#define V(n) { "vk" #n, (void *)v_##n, (void **)&vn_##n },
	V(CreateImage) V(CreateImageView) V(CreateFramebuffer) V(CreateShaderModule) V(CreateGraphicsPipelines) V(DestroyPipeline) V(DestroyDevice) V(GetSwapchainImagesKHR) V(UpdateDescriptorSets)
	V(CmdBeginRenderPass) V(CmdBeginRenderPass2) V(CmdBeginRenderPass2KHR) V(CmdBeginRendering) V(CmdBeginRenderingKHR) V(CmdBindPipeline) V(CmdBindDescriptorSets) V(CmdDraw) V(CmdDrawIndexed) V(CmdDispatch)
#undef V
};
static PFN_vkVoidFunction v_proc(const char *name, PFN_vkVoidFunction next)
{
	if (!next || !v_active() || rm_active()) return next;
	for (size_t i = 0; i < sizeof v_fns / sizeof *v_fns; i++) if (!strcmp(v_fns[i].name, name)) { *v_fns[i].next = (void *)next; return (PFN_vkVoidFunction)v_fns[i].fn; }
	return next;
}
