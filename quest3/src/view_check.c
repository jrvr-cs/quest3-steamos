#include "q2vrdisplay.c"

extern void exit(int);
extern int printf(const char *, ...);
#define CHECK(x) do { if (!(x)) { printf("FAILED line %d: %s\n", __LINE__, #x); exit(1); } } while (0)
static uint64_t made = 0x100000, bound, drawn[8], gone, modules;
static int draws, pipes, wrong, curves[2];
static uint64_t lit[8];
#define NEW(p) (*(uint64_t *)(p) = made += 64)
static VKAPI_ATTR VkResult VKAPI_CALL f_image(VkDevice d, const VkImageCreateInfo *c, const VkAllocationCallbacks *a, VkImage *o) { NEW(o); return 0; }
static VKAPI_ATTR VkResult VKAPI_CALL f_view(VkDevice d, const VkImageViewCreateInfo *c, const VkAllocationCallbacks *a, VkImageView *o) { NEW(o); return 0; }
static VKAPI_ATTR VkResult VKAPI_CALL f_frame(VkDevice d, const VkFramebufferCreateInfo *c, const VkAllocationCallbacks *a, VkFramebuffer *o) { NEW(o); return 0; }
static VKAPI_ATTR VkResult VKAPI_CALL f_shader(VkDevice d, const VkShaderModuleCreateInfo *c, const VkAllocationCallbacks *a, VkShaderModule *o) { modules++; NEW(o); return 0; }
static VKAPI_ATTR VkResult VKAPI_CALL f_pipe(VkDevice d, VkPipelineCache p, uint32_t n, const VkGraphicsPipelineCreateInfo *c, const VkAllocationCallbacks *a, VkPipeline *o)
{
	for (uint32_t i = 0; i < n; i++) {
		pipes++;
		NEW(&o[i]);
		const VkSpecializationInfo *v = c[i].pStages[1].pSpecializationInfo;
		if (!v) continue;
		const float *f = v->pData;
		if (v->mapEntryCount != 6 || v->dataSize != 24 || (f[5] != 0 && f[5] != 1) || f[0] < 0.9230f || f[0] > 0.9231f || f[1] < 1.5140f || f[1] > 1.5141f || f[2] < 1.0622f || f[2] > 1.0623f || f[3] < 1.5709f || f[3] > 1.5710f || f[4] != 0) wrong++;
		else curves[f[5] == 1]++;
		if (f[5] == 0) lit[curves[0] & 7] = *(uint64_t *)&o[i];
		if (c[i].pStages[0].pSpecializationInfo || !c[i].pStages[0].module || c[i].flags & VK_PIPELINE_CREATE_DERIVATIVE_BIT) wrong++;
	}
	return 0;
}
static VKAPI_ATTR void VKAPI_CALL f_nopipe(VkDevice d, VkPipeline p, const VkAllocationCallbacks *a) { gone++; }
static VKAPI_ATTR void VKAPI_CALL f_sets(VkDevice d, uint32_t n, const VkWriteDescriptorSet *w, uint32_t m, const VkCopyDescriptorSet *c) { }
static VKAPI_ATTR void VKAPI_CALL f_begin(VkCommandBuffer c, const VkRenderPassBeginInfo *b, VkSubpassContents s) { }
static VKAPI_ATTR void VKAPI_CALL f_bindp(VkCommandBuffer c, VkPipelineBindPoint b, VkPipeline p) { bound = (uint64_t)p; }
static VKAPI_ATTR void VKAPI_CALL f_binds(VkCommandBuffer c, VkPipelineBindPoint b, VkPipelineLayout l, uint32_t f, uint32_t n, const VkDescriptorSet *s, uint32_t m, const uint32_t *o) { }
static VKAPI_ATTR void VKAPI_CALL f_draw(VkCommandBuffer c, uint32_t a, uint32_t b, uint32_t d, int32_t e, uint32_t f) { drawn[draws++ & 7] = bound; }
static int clears; static uint32_t cleared;
static VKAPI_ATTR void VKAPI_CALL f_clear(VkCommandBuffer c, uint32_t n, const VkClearAttachment *a, uint32_t m, const VkClearRect *r) { clears++; cleared = r->rect.extent.width; if (n != 1 || m != 1 || a->clearValue.color.float32[3] != 0 || r->layerCount != 1) wrong++; }
#define USE(type, name, fn) type name = (type)v_proc("vk" #name, (PFN_vkVoidFunction)fn)
static PFN_vkCreateImage make_image; static PFN_vkCreateImageView make_view;
static VkImageView picture_as(uint32_t w, uint32_t h, uint32_t layers, VkFormat format)
{
	VkImageCreateInfo ii = { VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO, 0, 0, VK_IMAGE_TYPE_2D, format, { w, h, 1 }, 1, layers, 1, 0, 0x17 };
	VkImage image; make_image(0, &ii, 0, &image);
	VkImageViewCreateInfo vi = { VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO, 0, 0, image, VK_IMAGE_VIEW_TYPE_2D, format };
	VkImageView view; make_view(0, &vi, 0, &view);
	return view;
}
static VkImageView picture(uint32_t w, uint32_t h, uint32_t layers) { return picture_as(w, h, layers, 43); }

int main(void)
{
	DW = 3264; DH = 1744;
	VkDevice dv = (VkDevice)(uintptr_t)0x40;
	USE(PFN_vkCreateImage, CreateImage, f_image); USE(PFN_vkCreateImageView, CreateImageView, f_view); USE(PFN_vkCreateFramebuffer, CreateFramebuffer, f_frame);
	USE(PFN_vkCreateShaderModule, CreateShaderModule, f_shader); USE(PFN_vkDestroyPipeline, DestroyPipeline, f_nopipe); USE(PFN_vkCreateGraphicsPipelines, CreateGraphicsPipelines, f_pipe);
	USE(PFN_vkUpdateDescriptorSets, UpdateDescriptorSets, f_sets); USE(PFN_vkCmdBeginRenderPass, CmdBeginRenderPass, f_begin); USE(PFN_vkCmdBindPipeline, CmdBindPipeline, f_bindp);
	USE(PFN_vkCmdBindDescriptorSets, CmdBindDescriptorSets, f_binds); USE(PFN_vkCmdDrawIndexed, CmdDrawIndexed, f_draw);
	make_image = CreateImage; make_view = CreateImageView;
	uint32_t code[2] = { 7, 0 }, other[2] = { 1, 2 };
	uint32_t half = (2166136261u ^ 7) * 16777619u, back = 1;
	for (int i = 0; i < 5; i++) back *= 2 - 16777619u * back;
	code[1] = half ^ (V_UNLIT * back);
	VkShaderModule m[2];
	for (int i = 0; i < 2; i++) { VkShaderModuleCreateInfo mi = { VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, 0, 0, 8, i ? other : code }; CreateShaderModule(dv, &mi, 0, &m[i]); }
	VkPipeline pipe[2];
	for (int i = 0; i < 2; i++) {
		VkPipelineShaderStageCreateInfo st[2] = { { VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, 0, 0, VK_SHADER_STAGE_VERTEX_BIT, m[1], "main" }, { VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, 0, 0, VK_SHADER_STAGE_FRAGMENT_BIT, m[i], "main" } };
		VkGraphicsPipelineCreateInfo pi = { VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO, 0, VK_PIPELINE_CREATE_DERIVATIVE_BIT, 2, st };
		CHECK(!CreateGraphicsPipelines(dv, 0, 1, &pi, 0, &pipe[i]));
	}
	CHECK(pipes == 4 && modules == 3 && !wrong && curves[0] == 1 && curves[1] == 1);
	VkImageView screens = picture_as(3264, 1744, 1, 44), bright = picture_as(3264, 1744, 1, 50), eyes = picture(1440, 1556, 2);
	VkDescriptorSet set = (VkDescriptorSet)(uintptr_t)0x7000; VkCommandBuffer cb = (VkCommandBuffer)(uintptr_t)0x5000;
	const struct { uint32_t w, h, layers; int straight_source, pipe, ours; } tries[] = {
		{ 1920, 1080, 1, 1, 0, 1 }, { 1920, 1080, 1, 2, 0, 2 }, { 960, 540, 1, 1, 0, 1 }, { 1920, 1080, 1, 0, 0, 0 }, { 1920, 1080, 1, 1, 1, 0 }, { 3264, 1744, 1, 1, 0, 0 }, { 1920, 1080, 2, 1, 0, 0 }, { 1920, 1200, 1, 1, 0, 0 } };
	for (unsigned i = 0; i < sizeof tries / sizeof *tries; i++) {
		VkImageView to = picture(tries[i].w, tries[i].h, tries[i].layers);
		VkFramebufferCreateInfo fi = { VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, 0, 0, 0, 1, &to, tries[i].w, tries[i].h, 1 }; VkFramebuffer fb; CreateFramebuffer(dv, &fi, 0, &fb);
		VkDescriptorImageInfo im = { 0, tries[i].straight_source == 2 ? bright : tries[i].straight_source ? screens : eyes, 0 };
		VkWriteDescriptorSet w = { VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, 0, set, 9, 0, 1, VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE, &im };
		UpdateDescriptorSets(dv, 1, &w, 0, 0);
		VkRenderPassBeginInfo bi = { VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO, 0, 0, fb };
		CmdBeginRenderPass(cb, &bi, 0); CmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, pipe[tries[i].pipe]); CmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, 0, 0, 1, &set, 0, 0);
		draws = 0; CmdDrawIndexed(cb, 6, 1, 0, 0, 0);
		CHECK(draws == 1 && (drawn[0] != (uint64_t)pipe[tries[i].pipe]) == !!tries[i].ours && (drawn[0] == lit[1]) == (tries[i].ours == 2) && bound == (uint64_t)pipe[tries[i].pipe]);
	}
	VkImageView video = picture(1216, 4864, 1), eye = picture(3264, 1744, 1), small = picture(300, 200, 1);
	VkImageView aims[2] = { eye, small }, sources[2] = { video, bright };
	v_stream = "/proc/self/comm"; v_looked = 0; memset(v_lens, 0, sizeof v_lens);
	for (int i = 0; i < 4; i++) {
		VkImageView to = aims[i / 2];
		VkFramebufferCreateInfo fi = { VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, 0, 0, 0, 1, &to, 1, 1, 1 }; VkFramebuffer fb; CreateFramebuffer(dv, &fi, 0, &fb);
		VkDescriptorImageInfo im = { 0, sources[i % 2], 0 };
		VkWriteDescriptorSet w = { VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, 0, set, 9, 0, 1, VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE, &im };
		UpdateDescriptorSets(dv, 1, &w, 0, 0);
		VkRenderPassBeginInfo bi = { VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO, 0, 0, fb };
		CmdBeginRenderPass(cb, &bi, 0); CmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_GRAPHICS, pipe[1]);
		for (int n = 0; n <= i; n++) CmdDrawIndexed(cb, 6, 1, 0, 0, 0);
	}
	CHECK(v_lens[0].n == 1 && v_lens[0].k[2] == 1216 && v_lens[0].k[3] == 4864 && v_lens[0].k[5] == 3264 && v_lens[1].n == 2 && v_lens[1].k[2] == 3264 && v_lens[2].n == 3 && v_lens[2].k[6] == 200 && !v_lens[3].n);
	CHECK(v_lens[0].k[1] == ((2166136261u ^ 1) * 16777619u ^ 2) * 16777619u);
	v_lens_note(cb, v_since + 5000000001ull); CHECK(v_lens[1].n == 0);
	static const struct { uint32_t w, h; int video, second, draws, clears; } steps[] = { { 1520, 1644, 1, 0, 0, 1 }, { 1520, 1644, 1, 1, 1, 0 }, { 3264, 1744, 1, 0, 1, 0 }, { 1520, 1644, 0, 0, 1, 0 } };
	VkImageView film = picture_as(1216, 4864, 1, VK_FORMAT_G8_B8R8_2PLANE_420_UNORM);
	vn_CmdClearAttachments = f_clear;
	for (int off = 0; off < 2; off++) {
		v_stream = off ? "/nowhere" : "/proc/self/comm"; v_looked = 0;
		for (unsigned i = 0; i < sizeof steps / sizeof *steps; i++) {
			VkImageView to = picture(steps[i].w, steps[i].h, 2);
			VkFramebufferCreateInfo fi = { VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO, 0, 0, 0, 1, &to, 1, 1, 1 }; VkFramebuffer fb; CreateFramebuffer(dv, &fi, 0, &fb);
			VkRenderPassBeginInfo bi = { VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO, 0, 0, fb, { { 0, 0 }, { steps[i].w, steps[i].h } } };
			CmdBeginRenderPass(cb, &bi, 0); draws = clears = 0;
			for (int n = !steps[i].second; n < 2; n++) {
				VkDescriptorImageInfo im = { 0, steps[i].video && n ? film : bright, 0 };
				VkWriteDescriptorSet w = { VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, 0, set, 9, 0, 1, VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE, &im };
				UpdateDescriptorSets(dv, 1, &w, 0, 0);
				CmdDrawIndexed(cb, 6, 1, 0, 0, 0);
			}
			CHECK(draws == (off ? 1 + steps[i].second : steps[i].draws) && clears == (off ? 0 : steps[i].clears) && (!clears || cleared == steps[i].w));
		}
	}
	v_stream = "/nowhere"; v_looked = 0; CmdDrawIndexed(cb, 6, 1, 0, 0, 0); CHECK(!v_lens[0].n && !v_streams);
	DestroyPipeline(dv, pipe[0], 0); DestroyPipeline(dv, pipe[1], 0);
	CHECK(gone == 4);
	CHECK(!wrong);
	printf("screenshots get their own drawing step, nothing else does\n");
	exit(0);
}
